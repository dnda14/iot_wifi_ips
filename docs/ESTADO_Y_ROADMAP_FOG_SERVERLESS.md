# Diagnóstico del Proyecto y Roadmap: Fog Computing & Serverless IPS

> **Proyecto:** Sistema de Posicionamiento en Interiores Wi-Fi (IoT IPS)  
> **Rama analizada:** `feature/serverless-fog`  
> **Fecha de evaluación:** Noviembre 2026  

---

## 1. Visión General y Arquitectura

El proyecto busca evolucionar desde un prototipo monolítico tradicional (donde Android enviaba datos a un servidor central en Flask) hacia una **arquitectura híbrida de tres niveles** (Edge, Fog y Cloud Serverless), optimizada para baja latencia local, privacidad y resiliencia ante cortes de conectividad.

```mermaid
flowchart TD
    subgraph Edge ["1. Edge Tier (Dispositivos Móviles)"]
        A["App Android (Kotlin / Compose)"]
        A -->|"Wi-Fi Scan (RSSI)"| A
    end

    subgraph Fog ["2. Fog Tier (Red Local / LAN)"]
        FG["Fog Gateway (HTTP API :8000/:18082)"]
        KNN["Motor Local k-NN (ips_core)"]
        SQL[("Base de Datos Local (SQLite)")]
        OB["Cola Outbox Transaccional"]
        DASH_L["Dashboard Local en Tiempo Real"]

        A -->|"POST /api/reading (HTTP)"| FG
        FG -->|"Ventanas 15s"| KNN
        KNN --> SQL
        KNN --> DASH_L
        SQL --> OB
    end

    subgraph Cloud ["3. Cloud Serverless Tier (AWS)"]
        APIG["API Gateway (HTTP API)"]
        L_INGEST["Lambda Ingest"]
        L_QUERY["Lambda Query"]
        L_ALERTS["Lambda Alerts"]
        L_OFFLINE["Lambda Offline (Cron)"]
        DDB_W[("DynamoDB: windows")]
        DDB_D[("DynamoDB: devices_latest")]
        DDB_A[("DynamoDB: alert_state")]
        S3_ART[("S3: fingerprints / modelos")]
        S3_DASH[("S3: Dashboard Web Público")]
        SNS["SNS Topic (Alertas)"]

        OB -.->|"HTTPS POST /api/v1/windows (WAN)"| APIG
        APIG --> L_INGEST
        APIG --> L_QUERY
        L_INGEST --> DDB_W
        L_INGEST --> DDB_D
        DDB_W -->|"DynamoDB Streams"| L_ALERTS
        L_ALERTS --> SNS
        S3_ART -.->|"Sync modelos (latest.json)"| FG
    end
```

---

## 2. Lo que el Proyecto YA TIENE Implementado

El proyecto cuenta con una base de código sólida, desacoplada y con un alto estándar de pruebas automatizadas (>160 tests unitarios e integrados).

### A. Capa Edge (Android - `scanwifi/`)
* **Código base:** Aplicación nativa en Kotlin con Jetpack Compose ([MainActivity.kt](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/scanwifi/app/src/main/java/com/example/scanwifi/MainActivity.kt)).
* **Captura RSSI:** Escaneo periódico de puntos de acceso Wi-Fi usando el `WifiManager` de Android.
* **Envío continuo:** Emisión en tiempo real de pares `(device_id, router_bssid, rssi)` vía HTTP `POST /api/reading` hacia la IP local del nodo Fog.

### B. Núcleo Compartido (`shared/ips_core/`)
Biblioteca en Python puro sin dependencias externas pesadas, diseñada para ejecutarse tanto en el Fog como en AWS Lambda:
* **Modelos inmutables:** ([models.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/shared/ips_core/models.py)) Modelado tipado de lecturas, ventanas temporales agregadas, predicciones y fingerprints.
* **Agregación temporal:** ([preprocess.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/shared/ips_core/preprocess.py)) Agrupa lecturas en ventanas de 15 segundos y calcula media de RSSI, desviación estándar y conteo de muestras.
* **Motor k-NN:** ([knn.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/shared/ips_core/knn.py)) Clasificador k-NN ponderado por distancia euclidiana inversa. Tiene paridad numérica exacta demostrada contra el script analítico original del proyecto.
* **Idempotencia y Contratos:** ([idempotency.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/shared/ips_core/idempotency.py) y [validation.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/shared/ips_core/validation.py)) Generación de hashes SHA-256 canónicos para evitar duplicados de ventanas y validación estricta de payloads (201 Created, 200 Duplicate, 409 Conflict, 422 Unprocessable).

### C. Capa Fog (Gateway de Niebla - `fog/`)
* **Servidor HTTP local:** ([gateway.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/fog/gateway.py)) Expone endpoints para recibir lecturas (`/api/reading`), consultar estado (`/api/estado`), ubicación actual (`/api/ubicacion`) e historial (`/api/historial`).
* **Autonomía Offline:** Almacena cada predicción en SQLite local (`fog.sqlite3`) para funcionar completamente desconectado de internet.
* **Patrón Outbox:** ([outbox.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/fog/outbox.py)) Cola transaccional persistente que retiene los resúmenes agregados y los envía a la nube con backoff exponencial cuando hay conexión WAN.
* **Sincronización de Modelos:** ([model_sync.py](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/fog/model_sync.py)) Descarga atómica de nuevos mapas de fingerprint desde la nube.

### D. Capa Cloud Serverless (`cloud/`)
* **Infraestructura como Código:** Stack completo en Terraform ([cloud/terraform/](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/cloud/terraform/)) adaptado para sortear restricciones de permisos de AWS Academy / Vocareum (SCP de S3, uso de `LabRole`).
* **Lambdas Serverless:**
  * `health`: Diagnóstico del stack.
  * `ingest`: Ingesta y persistencia idempotente en DynamoDB.
  * `query`: Consulta de última ubicación e histórico de dispositivos.
  * `alerts`: Procesamiento reactivo sobre DynamoDB Streams ante cambios bruscos de zona o baja confianza.
  * `offline`: Tarea programada en EventBridge para marcar dispositivos inactivos.
* **Almacenamiento y Web:** Tablas DynamoDB (`windows`, `devices-latest`, `alert-state`) y buckets S3 para fingerprints y Dashboard estático ([dashboard/index.html](file:///c:/Users/Admin/Documents/coding/pro_mp/iot_wifi_ips/cloud/dashboard/index.html)).

---

## 3. Lo que FALTA para un Proyecto Completo de Fog + Serverless

Para elevar este MVP a un proyecto final riguroso (académico o de producción), se identifican las siguientes brechas por área:

### 3.1. En la Capa Edge (Android)
1. **Descubrimiento Automático del Nodo Fog (mDNS / Zeroconf / SSDP):**
   * *Situación actual:* La IP del servidor se configura a mano en la app móvil.
   * *Lo que falta:* El nodo Fog debe publicitarse en la red local (ej. `_ips-fog._tcp.local`) mediante Avahi/Bonjour. La app Android debe detectar el servicio automáticamente sin requerir que el usuario conozca la IP.
2. **Feedback Bidireccional y Visualización en el Móvil:**
   * *Situación actual:* La app envía lecturas a ciegas (`POST /api/reading`), pero no recibe su posición estimada para mostrarla al usuario que porta el teléfono.
   * *Lo que falta:* Implementar Server-Sent Events (SSE) o WebSocket liviano en el Fog para que el teléfono dibuje en un mapa interactivo su propia ubicación en vivo.
3. **Manejo del Wi-Fi Throttling de Android:**
   * *Situación actual:* Android limita los escaneos Wi-Fi en segundo plano a 4 escaneos cada 2 minutos.
   * *Lo que falta:* Implementar un *Foreground Service* con notificación persistente y documentar la activación del flag de desarrollador de escaneo sin restricciones para pruebas de laboratorio.

### 3.2. En la Capa Fog (Niebla)
1. **Contenerización y Despliegue Automatizado (Docker / Docker Compose):**
   * *Situación actual:* El gateway se lanza manualmente desde la terminal (`python3 -m fog.gateway ...`).
   * *Lo que falta:* Crear un `Dockerfile` optimizado (Python Alpine/Slim) y un `docker-compose.yml` que monte volúmenes persistentes para SQLite y el caché de modelos, listo para desplegarse en una Raspberry Pi o mini-PC.
2. **Colaboración Multi-Nodo Fog (Fog-to-Fog Handover):**
   * *Situación actual:* Existe un único nodo Fog contemplado.
   * *Lo que falta:* En edificios grandes existen múltiples nodos de niebla (uno por piso o sala). Se requiere definir el mecanismo de traspaso (*handover*) cuando el dispositivo cambia de cobertura entre dos nodos de niebla.
3. **Seguridad Local (mTLS o HTTPS en LAN):**
   * *Situación actual:* El tráfico dentro de la red local viaja en HTTP plano sin cifrar.
   * *Lo que falta:* Certificados TLS locales o autenticación mutua para evitar ataques de spoofing/inyección de lecturas en la LAN.

### 3.3. En la Capa Cloud Serverless
1. **Pipeline Automatizado de Reentrenamiento (MLOps Serverless):**
   * *Situación actual:* La sincronización de modelos en el Fog existe, pero la generación de nuevos fingerprints es manual.
   * *Lo que falta:* Una Lambda o AWS Step Functions nocturna que lea las ventanas acumuladas en S3/DynamoDB, re-calcule las matrices de fingerprint, evalúe la precisión y publique automáticamente `fingerprints/latest.json`.
2. **Suscripción Activa de Notificaciones (SNS a Email/Slack/Telegram):**
   * *Situación actual:* El tópico SNS existe y recibe eventos, pero no tiene suscripciones de entrega configuradas.
   * *Lo que falta:* Añadir suscripciones por correo confirmadas o integrar un webhook hacia Slack/Telegram para recepción inmediata de incidentes de seguridad/zona restringida.
3. **Protección Perimetral y Gestión de Cuotas (Rate Limiting):**
   * *Situación actual:* HTTP API valida el token dentro del código Lambda.
   * *Lo que falta:* Migrar a un Authorizer dedicado en API Gateway o migrar a REST API con Usage Plans para frenar ataques antes de invocar cómputo Lambda.

### 3.4. Métricas Experimentales y Análisis Comparativo (Vital para el Informe)
Para sustentar los beneficios de Fog Computing vs Cloud puro, es necesario levantar y documentar métricas reales:

| Métrica | Fog Computing (Local) | Cloud Puro (AWS Directo) | Beneficio Esperado |
|---|---|---|---|
| **Latencia de predicción** | ~5 ms – 20 ms | 150 ms – 600 ms (RTT WAN) | Reducción de >90% en tiempo de respuesta |
| **Consumo de ancho de banda WAN** | Resúmenes de 15 s (~2 KB por ventana) | Envío continuo de lecturas (~50 KB/min) | Reducción del 85% al 95% de tráfico hacia internet |
| **Tolerancia a fallos de red** | 100% operativo offline (SQLite + k-NN) | 0% (sistema paralizado sin internet) | Autonomía garantizada en contingencias |
| **Costos de cómputo Cloud** | Ingesta de 4 ventanas/minuto | Ingesta de decenas de lecturas/segundo | Ahorro drástico en invocaciones Lambda y writes DynamoDB |

---

## 4. Matriz de Priorización y Plan de Acción

```mermaid
flowchart LR
    Fase1["Fase 1: Operatividad y Métricas\n(Docker + Medición de Latencia/Tráfico)"] --> Fase2["Fase 2: Experiencia y Edge\n(mDNS + Visualización en Móvil)"]
    Fase2 --> Fase3["Fase 3: MLOps y Multi-Fog\n(Reentrenamiento Serverless + Handover)"]
```

> [!TIP]
> **Recomendación prioritaria para el informe:**
> Lo más valioso para demostrar el concepto de *Fog Computing* es ejecutar un benchmark comparativo usando el script de pruebas existente: medir el tiempo de respuesta local del Fog vs la API de AWS, y demostrar que al desconectar el cable de red el sistema local sigue funcionando y sincroniza todo al reconectarse.
