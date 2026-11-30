variable "aws_region" {
  description = "Region de AWS permitida por el laboratorio de Vocareum."
  type        = string
  default     = "us-east-1"
}

variable "aws_profile" {
  description = "Perfil de AWS CLI con credenciales temporales. null usa la cadena por defecto."
  type        = string
  default     = null
}

variable "project_name" {
  description = "Nombre corto del proyecto usado como prefijo de recursos."
  type        = string
  default     = "iot-wifi-ips"
}

variable "environment" {
  description = "Ambiente de despliegue."
  type        = string
  default     = "dev"
}

variable "lab_role_name" {
  description = "Rol existente de AWS Academy Learner Lab que usan las funciones Lambda."
  type        = string
  default     = "LabRole"
}

variable "fingerprint_version" {
  description = "Version inicial del fingerprint publicada en S3."
  type        = string
  default     = "v1"
}

variable "enable_public_dashboard" {
  description = "Intenta publicar el dashboard como sitio estatico S3. Si el lab lo bloquea, usar false."
  type        = bool
  default     = true
}

variable "alert_email" {
  description = "Correo opcional para la suscripcion SNS de alertas. Vacio deshabilita la suscripcion."
  type        = string
  default     = ""
}

variable "alert_confidence_threshold" {
  description = "Umbral de confianza por debajo del cual se genera una alerta."
  type        = number
  default     = 0.5

  validation {
    condition     = var.alert_confidence_threshold >= 0 && var.alert_confidence_threshold <= 1
    error_message = "alert_confidence_threshold debe estar entre 0 y 1."
  }
}

variable "alert_allowed_zones" {
  description = "Zonas consideradas autorizadas; cualquier otra genera alerta."
  type        = list(string)
  default     = ["interior"]
}

variable "alert_cooldown_seconds" {
  description = "Segundos minimos entre alertas de la misma regla y dispositivo."
  type        = number
  default     = 300

  validation {
    condition     = var.alert_cooldown_seconds >= 1
    error_message = "alert_cooldown_seconds debe ser positivo."
  }
}

variable "offline_threshold_seconds" {
  description = "Segundos sin actualizacion antes de alertar un dispositivo offline."
  type        = number
  default     = 600

  validation {
    condition     = var.offline_threshold_seconds >= 60
    error_message = "offline_threshold_seconds debe ser al menos 60."
  }
}

variable "offline_schedule" {
  description = "Expresion EventBridge para revisar dispositivos offline."
  type        = string
  default     = "rate(5 minutes)"
}
