<div align="center">

# WiFi Collaborative IPS

**Sistema de posicionamiento indoor mediante conocimiento colaborativo entre dispositivos móviles**

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Kotlin](https://img.shields.io/badge/Kotlin-7F52FF?logo=kotlin&logoColor=white)
![Android](https://img.shields.io/badge/Android-3DDC84?logo=android&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Estado](https://img.shields.io/badge/Estado-Prototipo%20experimental-orange)

[Arquitectura](#arquitectura) · [Algoritmo](#algoritmo-de-localización) · [Instalación](#instalación-y-ejecución) · [Evaluación](#evaluación-experimental)

</div>

## Descripción

WiFi Collaborative IPS es un prototipo de Internet de las Cosas (IoT) orientado a estimar la ubicación de dispositivos móviles en ambientes interiores mediante las intensidades de señal WiFi (RSSI). A diferencia de un sistema de fingerprinting exclusivamente individual, incorpora conocimiento histórico de otros dispositivos con características técnicas similares.

El sistema integra una aplicación Android para la captura de señales y visualización de la posición, un servidor central FastAPI para el procesamiento estadístico y un dashboard web para supervisar las estimaciones y su historial.

> **Objetivo:** evaluar si la transferencia de conocimiento entre dispositivos heterogéneos permite mejorar el posicionamiento indoor cuando el conocimiento propio es limitado o inexistente.

Esta rama (`feature/wifi-colaborativo`) contiene una implementación independiente de la arquitectura Fog/Cloud/Edge del mismo repositorio.

## Entorno experimental

| Elemento | Configuración |
|---|---|
| Ambientes | Laboratorios 3 y 4 |
| Puntos de referencia | 24 (9 interiores y 3 exteriores por laboratorio) |
| Puntos de acceso de referencia | 7 (S1–S7) |
| Dispositivos participantes | 5 |
| Medición | RSSI en dBm |
| Representación espacial | Identificadores discretos, p. ej. `LAB3_P09` |
| Vector estadístico | 28 características: 4 por router |

Los dispositivos del catálogo corresponden a Samsung Galaxy A14 5G, Redmi Note 13, Google Pixel 8, Samsung Galaxy A35 5G y Redmi 14C. No todos los dispositivos cuentan con mediciones en todos los puntos.

## Arquitectura

```mermaid
flowchart TD
    AP["Routers WiFi S1–S7"] --> CAP["Percepción: escaneo Android"]
    CAP --> NET["Red: cliente REST / HTTPS"]
    NET --> API["FastAPI: token y localización"]
    DATA[("Mediciones históricas")] --> STAT["Perfiles estadísticos"]
    STAT --> LOC["Motor de localización colaborativa"]
    API --> LOC
    LOC --> API
    API --> APP["Aplicación Android: mapa y confianza"]
    API --> DB[("SQLite: historial")]
    DB --> WEB["Dashboard web"]
    SEC["Seguridad transversal: claves y tokens"] -.-> NET
    SEC -.-> API
    SEC -.-> WEB
```

| Capa | Responsabilidad |
|---|---|
| Percepción | Captura de BSSID y RSSI; identificación de routers de referencia. |
| Red | Intercambio de solicitudes REST mediante HTTPS. |
| Procesamiento | Ingesta, perfiles estadísticos, similitud y estimación espacial. |
| Aplicación | Mapa móvil, servicio de posicionamiento y dashboard. |
| Seguridad transversal | Clave de acceso, tokens temporales y protección de consultas administrativas. |
| Persistencia (soporte) | Registro local de estimaciones mediante SQLite. |

## Algoritmo de localización

El motor implementa **fingerprinting estadístico colaborativo con similitud técnica y una función de pérdida normalizada por varianza**. No utiliza triangulación ni coordenadas GPS para estimar el punto.

### 1. Construcción de perfiles

Para cada combinación dispositivo–punto–router se calculan:

| Característica | Significado |
|---|---|
| Media | Intensidad RSSI promedio |
| Varianza muestral | Variabilidad de la señal |
| Muestras | Número de observaciones válidas |
| Detección | Proporción de escaneos que contienen el router |

Las capturas históricas se agrupan en ventanas aproximadas de 500 ms, se deduplican observaciones con tolerancia de 150 ms y se descartan lecturas con edad superior a 5 s. La tasa de detección es condicional a las ventanas conservadas con routers conocidos; no representa todos los escaneos posibles.

### 2. Selección y fusión del conocimiento

Para cada punto candidato se selecciona el donante disponible con mayor similitud técnica. Si existe un perfil propio, se combina con el perfil del donante.

| Atributo | Peso inicial |
|---|---:|
| Modelo | 4 |
| SoC | 3 |
| Marca | 1 |
| Android | 1 |
| RAM | 0.5 |

Los campos desconocidos se omiten. La similitud se transforma al intervalo [0.2, 1]. La fusión por router pondera las medias y varianzas según la similitud y el número de muestras (factor `min(1, n/10)`). La varianza combinada incorpora también la dispersión entre medias.

### 3. Estimación espacial

```mermaid
flowchart TD
    A["Escaneo WiFi"] --> B{"Al menos dos routers conocidos"}
    B -- No --> X["Señales insuficientes"]
    B -- Sí --> C["Evaluar cada punto con perfiles disponibles"]
    C --> D["Seleccionar donante y fusionar perfiles"]
    D --> E["Calcular pérdida RSSI y penalizaciones"]
    E --> F{"Candidatos con al menos dos coincidencias"}
    F -- No --> Y["Sin conocimiento comparable"]
    F -- Sí --> G["Ordenar por menor pérdida"]
    G --> H["Punto estimado, fuentes y confianza"]
```

Para cada router observado con perfil disponible, el componente RSSI de la pérdida es:

$$
L_j = \frac{(r_j-\mu_j)^2}{v_j}+\ln(v_j/16)
$$

Aquí $r_j$ es la media observada, $\mu_j$ la media fusionada y $v_j$ la varianza combinada regularizada (mínimo 16 antes de añadir la incertidumbre de la observación). Se añade una penalización por discrepancia en detección y una penalización de 8 por router observado sin perfil disponible. La pérdida total se divide entre el número de routers detectados.

Se selecciona el candidato con menor pérdida. La confianza combina margen respecto al segundo candidato, ajuste y cobertura. Es un indicador heurístico, **no una probabilidad calibrada de acierto**.

## Estructura del repositorio

```text
wifi_colaborativo/
├── datos/                     # Mediciones históricas TXT
├── resultados/                # Perfiles y vectores exportados
├── scanwifi/                  # Aplicación Android (Kotlin)
├── server/
│   ├── application/           # Servicio y dashboard HTML
│   ├── network/               # Rutas REST y esquemas
│   ├── perception/            # Catálogo de dispositivos y routers
│   ├── processing/            # Ingesta, estadísticas y localización
│   ├── security/              # Tokens y acceso administrativo
│   ├── storage/               # Historial SQLite
│   ├── app.py                 # Entrada FastAPI
│   ├── model.py               # Fachada de compatibilidad
│   ├── test_model.py          # Pruebas unitarias
│   └── requirements.txt
├── ARQUITECTURA.md
└── README.md
```

## Instalación y ejecución

### Requisitos

- Python compatible con las dependencias de `server/requirements.txt`.
- JDK y Android SDK compatibles con la configuración Gradle del proyecto.
- Git y, para pruebas remotas, ngrok u otro mecanismo HTTPS confiable.

### 1. Descargar la rama

```bash
git clone --branch feature/wifi-colaborativo --single-branch https://github.com/dnda14/iot_wifi_ips.git
cd iot_wifi_ips
```

### 2. Preparar el servidor (Windows PowerShell)

```powershell
cd server
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:WIFI_ENROLL_KEY = Read-Host 'Clave de acceso móvil'
$env:WIFI_ADMIN_KEY = Read-Host 'Clave administrativa'
.\.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Usar claves largas, aleatorias y diferentes. No guardar claves reales en el repositorio. El servidor carga los perfiles desde `datos/` al iniciar.

### 3. Habilitar HTTPS para el celular

En otra terminal, con ngrok instalado y configurado:

```powershell
ngrok http 8000
```

Copiar la URL HTTPS de `Forwarding`. Mantener ambas terminales abiertas. Para un despliegue permanente, utilizar un dominio y TLS confiable; el túnel es únicamente una opción de prueba. No exponer datos sensibles mediante un túnel público.

### 4. Compilar e instalar Android

Desde la raíz del repositorio:

```powershell
cd scanwifi
.\gradlew.bat assembleDebug
```

El APK se genera en `app/build/outputs/apk/debug/app-debug.apk`. También se puede abrir `scanwifi/` en Android Studio y ejecutar la aplicación desde allí.

En el celular, activar WiFi y ubicación, conceder permisos de ubicación precisa, introducir la URL HTTPS base, la clave de acceso móvil y el identificador del participante si corresponde. Pulsar **Conectar y localizar**. Actualmente se realiza una solicitud por pulsación.

### 5. Dashboard y API

Abrir `http://127.0.0.1:8000/` en el equipo servidor e introducir la clave administrativa en el dashboard.

| Método | Ruta | Función |
|---|---|---|
| GET | `/` | Dashboard web |
| GET | `/health` | Número de perfiles cargados |
| POST | `/token` | Emisión de token temporal (900 s) |
| POST | `/locate` | Estimación de ubicación con token Bearer |
| GET | `/api/dashboard` | Historial y últimas estimaciones (clave administrativa) |
| GET | `/api/perfiles` | Perfiles estadísticos (clave administrativa) |
| GET | `/docs` | Documentación interactiva Swagger |

El dashboard actualiza sus consultas cada tres segundos y muestra hasta 200 registros recientes del historial. Los tokens se mantienen en memoria; reiniciar el servidor invalida las sesiones existentes. La clave compartida no constituye autenticación individual de producción.

## Datos y reproducibilidad

Los TXT utilizan una cabecera CSV:

```csv
timestamp_ms,fecha_hora,lugar,fuente,bssid,ssid,rssi_dbm,frecuencia_mhz,edad_s
```

Desde `server/`, ejecutar:

```powershell
.\.venv\Scripts\python -m processing.generate_profiles
.\.venv\Scripts\python -m unittest -v
```

| Archivo generado | Contenido |
|---|---|
| `resultados/dispositivos.json` | Catálogo técnico |
| `resultados/perfiles_estadisticos.csv` | Estadísticas por dispositivo, punto y router |
| `resultados/vectores_wifi.csv` | Vectores de 28 características |

Los valores no observados no se sustituyen por RSSI cero. Una varianza muestral requiere al menos dos observaciones. Antes de compartir mediciones, revisar identificadores de participantes, BSSID de terceros y permisos de publicación.

## Evaluación experimental

La comunicación Android–FastAPI y las solicitudes de autenticación y localización han sido comprobadas mediante respuestas HTTP 200. La precisión espacial aún debe evaluarse en los laboratorios.

| Experimento previsto | Propósito |
|---|---|
| Fingerprinting global | Línea base sin personalización |
| Fingerprinting individual | Medir el aporte del conocimiento propio |
| Fingerprinting colaborativo | Medir el aporte de la transferencia de conocimiento |
| Exclusión de un dispositivo | Evaluar el arranque en frío |
| Pruebas en vivo | Evaluar precisión, cobertura, confianza y latencia |

La comparación individual/global requiere habilitar modos de evaluación separados: el motor actual fusiona el perfil propio y el donante cuando están disponibles. Se deben separar las sesiones de entrenamiento y prueba para evitar fuga de datos. No se reportan porcentajes de exactitud hasta disponer de resultados experimentales.

## Estado y trabajo futuro

- [x] Captura WiFi en Android y arquitectura por capas.
- [x] Generación de perfiles estadísticos y localización colaborativa.
- [x] API REST, tokens temporales y dashboard con historial.
- [x] Prueba de comunicación mediante HTTPS.
- [ ] Evaluación espacial en vivo y comparación de modelos.
- [ ] Calibración RSSI entre dispositivos y similitud empírica.
- [ ] Seguimiento continuo y calibración de confianza.
- [ ] Autenticación individual y endurecimiento de seguridad.

---

<div align="center">

Proyecto académico de IoT · Posicionamiento indoor · WiFi Fingerprinting colaborativo

</div>
