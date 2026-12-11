# WiFi colaborativo — prototipo
Servidor central Python + Android (proyecto scanwifi original, actividad de posicionamiento nueva). No se importaron datos antiguos, Fog, Cloud ni credenciales del RAR. El colector anterior se conserva como texto para referencia.

## Datos
Copiar únicamente los TXT nuevos a datos/ (por ejemplo arleen_lab3_1.txt). Cabecera CSV: timestamp_ms,fecha_hora,lugar,fuente,bssid,ssid,rssi_dbm,frecuencia_mhz,edad_s. Participantes reconocidos: arleen, sebastian, cristhian, jazmin, wilson. Se carga al arrancar el servidor. No se incluyen mediciones. Se agrupan filas en ventanas de 500 ms y se deduplican capturas aproximadas por edad (150 ms); se excluye fuente distinta de scan y edad >5 s. Son parámetros preliminares; los escaneos sin routers objetivo no se cuentan, por lo que la detección es condicional. Para datos futuros registrar scan_id y timestamp original de cada lectura. No se eliminan atípicos automáticamente.

## Arranque Windows PowerShell
Desde server:
```
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:WIFI_ENROLL_KEY = 'cambiar-por-una-clave-larga-aleatoria'
.\.venv\Scripts\python -m uvicorn app:app --host 0.0.0.0 --port 8443 --ssl-certfile cert.pem --ssl-keyfile key.pem
```
Necesitas certificado TLS válido para el hostname del servidor y confiable para Android (por ejemplo dominio propio y certificado de CA pública); no se incluyen certificados ni se desactiva la validación TLS. Abrir puerto 8443 en firewall solo para la red de prueba. /health informa número de perfiles; /docs permite probar API. Token aleatorio de 15 min en memoria, clave compartida de laboratorio; no es autenticación individual de producción. El participante es declarado y cotejado con modelo, no prueba identidad. No usar datos sensibles.

## Android
Abrir scanwifi en Android Studio, sincronizar Gradle e instalar. Se conserva SDK del proyecto original. Introducir URL HTTPS, clave y opcionalmente participante. Pulsar Conectar y localizar y conceder ubicación precisa; activar WiFi y ubicación del sistema. Android limita escaneos. La app muestra punto, fuentes y confianza heurística. Actualmente se solicita un escaneo por pulsación; inicio automático tras autenticación persistente y escaneo continuo quedan pendientes. No se guardan claves en texto plano. El modelo técnico usa marca/modelo/Android de la app; SoC y RAM se pueden aportar vía API. No se ha compilado Android en este entorno.

## Algoritmo
Por dispositivo/punto/router: media, varianza muestral, n y detección. Por punto selecciona el donante con mayor similitud técnica disponible y combina con perfil propio si existe. Pesos iniciales de similitud: modelo 4, SoC 3, marca 1, Android 1, RAM 0.5; ignora campos desconocidos. Combina medias y varianzas incluyendo dispersión entre medias, ponderando por similitud y número de muestras. Penaliza ausencia y distancia RSSI normalizada por varianza. Confianza heurística usa margen frente al segundo candidato, ajuste y cobertura; no es probabilidad calibrada. No aprende de predicciones sin etiquetas. Mapa esquemático de 24 puntos, S3 aproximado en P3. Sin distancias métricas.

## Validación pendiente
Separar sesiones de entrenamiento y prueba; excluir un dispositivo completo para evaluar arranque en frío; comparar modelo global, propio y colaborativo; exactitud por punto/lab, matriz de confusión y calibración de confianza. Agregar identidad individual, revocación, límites de peticiones, almacenamiento persistente, calibración RSSI entre equipos y actualización controlada de perfiles. Pruebas unitarias: cd server; python -m unittest -v.
