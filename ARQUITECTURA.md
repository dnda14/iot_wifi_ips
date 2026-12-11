# Arquitectura por capas

- Percepción: Android `perception/WifiCapture.kt`; servidor `perception/catalog.py`.
- Red: Android `network/ApiClient.kt`; servidor `network/routes.py` y `schemas.py`.
- Procesamiento: servidor `processing/ingestion.py`, `statistics.py`, `localization.py`.
- Aplicación: Android `MainActivity.kt` y `application/Floor.kt`; servidor `application/service.py`.
- Seguridad transversal: Android `security/TokenSession.kt`, HTTPS en ApiClient; servidor `security/tokens.py`.

Se conserva el algoritmo anterior y el contrato REST. `model.py` es una fachada de compatibilidad para las pruebas. Ejecutar desde server con los comandos del README original. Los tokens son temporales en memoria; la clave compartida no acredita identidad individual. No hay Keystore ni conexión automática todavía. No se incluye Fog ni Cloud. No se incluyen mediciones.
