from django.db import models


class EstadoSolicitudFinanciacion(models.TextChoices):
    PENDING_USER_REGISTRATION = 'PENDING_USER_REGISTRATION', 'Pendiente de registro del usuario'
    PENDING_TERMS = 'PENDING_TERMS', 'Pendiente de terminos'
    PENDING_DOCUMENT = 'PENDING_DOCUMENT', 'Pendiente de documento'
    PENDING_GUARDIAN = 'PENDING_GUARDIAN', 'Pendiente de tutor'
    PENDING_MANUAL_REVIEW = 'PENDING_MANUAL_REVIEW', 'Pendiente de revision manual'
    CORRECTION_REQUIRED = 'CORRECTION_REQUIRED', 'Correccion requerida'
    APPROVED = 'APPROVED', 'Aprobada; curso autorizado'
    REJECTED = 'REJECTED', 'Rechazada'
    PENDING_PROMISSORY_NOTE = 'PENDING_PROMISSORY_NOTE', 'Pendiente de pagare'
    PENDING_SIGNATURE = 'PENDING_SIGNATURE', 'Pendiente de firma'
    ACTIVE = 'ACTIVE', 'Activa'
    PAYMENT_REPORTED = 'PAYMENT_REPORTED', 'Pago reportado'
    PAYMENT_UNDER_REVIEW = 'PAYMENT_UNDER_REVIEW', 'Pago en revision'
    PAID = 'PAID', 'Pagada'
    CANCELLED = 'CANCELLED', 'Cancelada'


class RolParticipante(models.TextChoices):
    STUDENT = 'STUDENT', 'Estudiante'
    GUARDIAN = 'GUARDIAN', 'Tutor'
    PRINCIPAL_DEBTOR = 'PRINCIPAL_DEBTOR', 'Deudor principal'


class RelacionEstudiante(models.TextChoices):
    SELF = 'SELF', 'La misma persona'
    MOTHER = 'MOTHER', 'Madre'
    FATHER = 'FATHER', 'Padre'
    LEGAL_GUARDIAN = 'LEGAL_GUARDIAN', 'Representante legal declarado'
    FAMILY_MEMBER = 'FAMILY_MEMBER', 'Familiar'
    OTHER = 'OTHER', 'Otra relacion declarada'


class TipoDocumentoIdentidad(models.TextChoices):
    CC = 'CC', 'Cedula de ciudadania'
    TI = 'TI', 'Tarjeta de identidad'
    CE = 'CE', 'Cedula de extranjeria'
    RC = 'RC', 'Registro civil'
    PASSPORT = 'PASSPORT', 'Pasaporte'
    OTHER = 'OTHER', 'Otro'


class TipoConsentimiento(models.TextChoices):
    TERMS = 'TERMS', 'Terminos y condiciones'
    DATA_PROCESSING = 'DATA_PROCESSING', 'Tratamiento de datos'
    CREDIT_AUTHORIZATION = 'CREDIT_AUTHORIZATION', 'Autorizacion de financiacion'


class TipoDocumentoFinanciacion(models.TextChoices):
    STUDENT_IDENTIFICATION = 'STUDENT_IDENTIFICATION', 'Identificacion del estudiante'
    GUARDIAN_IDENTIFICATION = 'GUARDIAN_IDENTIFICATION', 'Identificacion del tutor'
    DEBTOR_IDENTIFICATION = 'DEBTOR_IDENTIFICATION', 'Identificacion del posible deudor'
    INCOME_CERTIFICATE = 'INCOME_CERTIFICATE', 'Certificado de ingresos'
    ENROLLMENT_EVIDENCE = 'ENROLLMENT_EVIDENCE', 'Evidencia de matricula'
    OTHER_EDUCATIONAL = 'OTHER_EDUCATIONAL', 'Otro documento educativo'
    STUDENT_ID_FRONT = 'STUDENT_ID_FRONT', 'Identificacion del estudiante - frente'
    STUDENT_ID_BACK = 'STUDENT_ID_BACK', 'Identificacion del estudiante - reverso'
    GUARDIAN_ID_FRONT = 'GUARDIAN_ID_FRONT', 'Identificacion del tutor - frente'
    GUARDIAN_ID_BACK = 'GUARDIAN_ID_BACK', 'Identificacion del tutor - reverso'
    OTHER = 'OTHER', 'Otro documento (anterior)'


TIPOS_DOCUMENTO_IDENTIDAD_CAMARA = (
    TipoDocumentoFinanciacion.STUDENT_ID_FRONT,
    TipoDocumentoFinanciacion.STUDENT_ID_BACK,
    TipoDocumentoFinanciacion.GUARDIAN_ID_FRONT,
    TipoDocumentoFinanciacion.GUARDIAN_ID_BACK,
)


class EstadoValidacionDocumento(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente de revision'
    APPROVED = 'APPROVED', 'Aceptado'
    REJECTED = 'REJECTED', 'Rechazado'


class EstadoEscaneoDocumento(models.TextChoices):
    PENDING_SECURITY_SCAN = 'PENDING_SECURITY_SCAN', 'Pendiente de escaneo de seguridad'
    SAFE = 'SAFE', 'Sin hallazgos reportados por el escaner'
    BLOCKED = 'BLOCKED', 'Bloqueado por seguridad'


class EstadoIntentoEscaneoDocumento(models.TextChoices):
    STARTED = 'STARTED', 'Iniciado'
    CLEAN = 'CLEAN', 'Limpio'
    INFECTED = 'INFECTED', 'Amenaza detectada'
    ERROR = 'ERROR', 'Error operativo'


class OrigenIntentoEscaneoDocumento(models.TextChoices):
    ADMIN = 'ADMIN', 'Administrador'
    COMMAND = 'COMMAND', 'Comando de recuperacion'
    AUTOMATIC = 'AUTOMATIC', 'Orquestacion automatica'


class EstadoValidacionIADocumento(models.TextChoices):
    STARTED = 'STARTED', 'Iniciada'
    AUTO_APPROVED = 'AUTO_APPROVED', 'Aceptacion automatica concluyente'
    AUTO_REJECTED = 'AUTO_REJECTED', 'Rechazo automatico concluyente'
    MANUAL_REVIEW = 'MANUAL_REVIEW', 'Requiere revision manual'
    ERROR = 'ERROR', 'Fallo tecnico'


class EstadoProcesamientoContenidoDocumento(models.TextChoices):
    STARTED = 'STARTED', 'Iniciado'
    ACCEPTED = 'ACCEPTED', 'Aceptado'
    CORRECTION_REQUIRED = 'CORRECTION_REQUIRED', 'Correccion requerida'
    RETRYING = 'RETRYING', 'Pendiente de reintento'
    MANUAL_EXCEPTION = 'MANUAL_EXCEPTION', 'Excepcion manual'
    FAILED = 'FAILED', 'Fallido'
    OBSOLETE = 'OBSOLETE', 'Version obsoleta'


class CategoriaContenidoDocumento(models.TextChoices):
    EMPLOYMENT_CERTIFICATE = 'EMPLOYMENT_CERTIFICATE', 'Certificado laboral'
    INCOME_CERTIFICATE = 'INCOME_CERTIFICATE', 'Certificado de ingresos'
    INCOME_AND_WITHHOLDING_CERTIFICATE = (
        'INCOME_AND_WITHHOLDING_CERTIFICATE',
        'Certificado de ingresos y retenciones',
    )
    BANK_STATEMENT = 'BANK_STATEMENT', 'Extracto bancario'
    BANK_ACCOUNT_CERTIFICATE = (
        'BANK_ACCOUNT_CERTIFICATE',
        'Certificacion bancaria de titularidad',
    )
    PAYSLIP = 'PAYSLIP', 'Desprendible de nomina'
    ENROLLMENT_EVIDENCE = 'ENROLLMENT_EVIDENCE', 'Soporte de matricula'
    UNRELATED = 'UNRELATED', 'Documento ajeno'
    INCONCLUSIVE = 'INCONCLUSIVE', 'No concluyente'


class MetodoExtraccionContenido(models.TextChoices):
    IMAGE = 'IMAGE', 'Imagen original'
    PDF_TEXT = 'PDF_TEXT', 'Texto PDF'
    PDF_RENDER = 'PDF_RENDER', 'Paginas PDF renderizadas'
    PDF_HYBRID = 'PDF_HYBRID', 'Texto y paginas renderizadas'


class OrigenValidacionIADocumento(models.TextChoices):
    ADMIN = 'ADMIN', 'Administrador'
    COMMAND = 'COMMAND', 'Comando operativo'
    AUTOMATIC = 'AUTOMATIC', 'Orquestacion automatica'


class MotivoRechazoDocumento(models.TextChoices):
    UNREADABLE = 'UNREADABLE', 'Documento ilegible'
    INCOMPLETE = 'INCOMPLETE', 'Documento incompleto'
    WRONG_DOCUMENT = 'WRONG_DOCUMENT', 'Tipo documental incorrecto'
    EXPIRED = 'EXPIRED', 'Documento vencido'
    DATA_MISMATCH = 'DATA_MISMATCH', 'Datos no coinciden'
    OTHER = 'OTHER', 'Otro motivo controlado'


class EstadoEvidenciaMatricula(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente de revision'
    ACCEPTED = 'ACCEPTED', 'Aceptada'
    REJECTED = 'REJECTED', 'Rechazada'


class TipoEventoParticipante(models.TextChoices):
    CREATED = 'CREATED', 'Creado'
    UPDATED = 'UPDATED', 'Actualizado'


class OrigenCapturaDocumento(models.TextChoices):
    INSTITUTION_API = 'INSTITUTION_API', 'API institucional'
    USER_UPLOAD = 'USER_UPLOAD', 'Carga del usuario'
    CAMERA = 'CAMERA', 'Camara'
    WEBRTC_CAMERA = 'WEBRTC_CAMERA', 'Camara WebRTC'
    NATIVE_CAMERA_FALLBACK = (
        'NATIVE_CAMERA_FALLBACK',
        'Camara nativa del telefono',
    )
    INTERNAL = 'INTERNAL', 'Generado internamente'


ORIGENES_CAPTURA_IDENTIDAD = (
    OrigenCapturaDocumento.CAMERA,
    OrigenCapturaDocumento.WEBRTC_CAMERA,
    OrigenCapturaDocumento.NATIVE_CAMERA_FALLBACK,
)


class MetodoCalculoFinanciero(models.TextChoices):
    FRENCH_AMORTIZATION = 'FRENCH_AMORTIZATION', 'Anualidad francesa'


class EstadoConfiguracionFinanciera(models.TextChoices):
    DRAFT = 'DRAFT', 'Borrador'
    ACTIVE = 'ACTIVE', 'Activa'
    RETIRED = 'RETIRED', 'Retirada'


class PoliticaRedondeoFinanciero(models.TextChoices):
    COP_PESO_HALF_UP = 'COP_PESO_HALF_UP', 'COP al peso, mitad hacia arriba'


class PoliticaCausacionInteres(models.TextChoices):
    DAILY_30 = 'DAILY_30', 'Prorrateo diario, base comercial de 30 dias'


class PropositoInvitacionContinuacion(models.TextChoices):
    CONTINUE_APPLICATION = 'CONTINUE_APPLICATION', 'Continuar solicitud'


class EstadoInvitacionContinuacion(models.TextChoices):
    ACTIVE = 'ACTIVE', 'Activa'
    CONSUMED = 'CONSUMED', 'Consumida'
    REVOKED = 'REVOKED', 'Revocada'


class TipoEventoInvitacion(models.TextChoices):
    ISSUED = 'ISSUED', 'Emitida'
    REVOKED = 'REVOKED', 'Revocada'
    CONSUMED = 'CONSUMED', 'Consumida'
    DELIVERY_SCHEDULED = 'DELIVERY_SCHEDULED', 'Entrega programada'
    DELIVERY_STARTED = 'DELIVERY_STARTED', 'Entrega iniciada'
    DELIVERY_SENT = 'DELIVERY_SENT', 'Entrega enviada'
    DELIVERY_FAILED = 'DELIVERY_FAILED', 'Entrega fallida'


class CanalEntregaInvitacion(models.TextChoices):
    EMAIL = 'EMAIL', 'Correo electronico'


class EstadoEntregaInvitacion(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente'
    SENDING = 'SENDING', 'En envio'
    SENT = 'SENT', 'Enviada'
    FAILED = 'FAILED', 'Fallida'
    CANCELLED = 'CANCELLED', 'Cancelada'
    SUPERSEDED = 'SUPERSEDED', 'Reemplazada'


class OrigenEntregaInvitacion(models.TextChoices):
    INITIAL = 'INITIAL', 'Inicial'
    AUTOMATIC_RETRY = 'AUTOMATIC_RETRY', 'Reintento automatico'
    MANUAL_REISSUE = 'MANUAL_REISSUE', 'Reemision manual'
    SCHEDULED_REMINDER = 'SCHEDULED_REMINDER', 'Recordatorio programado'


class EstadoEnlaceCapturaMovil(models.TextChoices):
    ACTIVE = 'ACTIVE', 'Activo'
    CONSUMED = 'CONSUMED', 'Consumido'
    REVOKED = 'REVOKED', 'Revocado'


class EstadoEntregaCapturaMovil(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente'
    SENDING = 'SENDING', 'En envio'
    SENT = 'SENT', 'Enviada'
    FAILED = 'FAILED', 'Fallida'


class TipoEventoEnlaceCapturaMovil(models.TextChoices):
    ISSUED = 'ISSUED', 'Emitido'
    REVOKED = 'REVOKED', 'Revocado'
    DELIVERY_STARTED = 'DELIVERY_STARTED', 'Entrega iniciada'
    DELIVERY_SENT = 'DELIVERY_SENT', 'Entrega enviada'
    DELIVERY_FAILED = 'DELIVERY_FAILED', 'Entrega fallida'
    CONSUMED = 'CONSUMED', 'Consumido'


class TipoEventoSeguridadFinanciacion(models.TextChoices):
    UNAUTHORIZED_APPLICATION_ACCESS = (
        'UNAUTHORIZED_APPLICATION_ACCESS',
        'Acceso no autorizado a solicitud',
    )
    INVITATION_ACCOUNT_MISMATCH = (
        'INVITATION_ACCOUNT_MISMATCH',
        'Cuenta no coincide con invitacion',
    )
    REASSOCIATION_ATTEMPT = (
        'REASSOCIATION_ATTEMPT',
        'Intento de reasociacion',
    )
    MOBILE_CAPTURE_CONTEXT_MISMATCH = (
        'MOBILE_CAPTURE_CONTEXT_MISMATCH',
        'Contexto movil no autorizado',
    )


class TipoDecisionRevisionEducativa(models.TextChoices):
    APPROVED = 'APPROVED', 'Aprobar expediente y continuar a pagare'
    REJECTED = 'REJECTED', 'Rechazar'
    CORRECTION_REQUESTED = (
        'CORRECTION_REQUESTED',
        'Solicitar correcciones',
    )


class MotivoDecisionRevisionEducativa(models.TextChoices):
    REQUIREMENTS_VERIFIED = (
        'REQUIREMENTS_VERIFIED',
        'Requisitos verificados',
    )
    INCOMPLETE_INFORMATION = (
        'INCOMPLETE_INFORMATION',
        'Informacion incompleta',
    )
    UNREADABLE_DOCUMENT = (
        'UNREADABLE_DOCUMENT',
        'Documento ilegible',
    )
    IDENTITY_MISMATCH = (
        'IDENTITY_MISMATCH',
        'Inconsistencia de identidad',
    )
    GUARDIANSHIP_NOT_VERIFIED = (
        'GUARDIANSHIP_NOT_VERIFIED',
        'Representacion no verificada',
    )
    ENROLLMENT_NOT_VERIFIED = (
        'ENROLLMENT_NOT_VERIFIED',
        'Matricula no verificada',
    )
    OTHER = 'OTHER', 'Otro motivo controlado'


class RequisitoCorreccionEducativa(models.TextChoices):
    STUDENT = 'STUDENT', 'Datos del estudiante'
    GUARDIAN = 'GUARDIAN', 'Datos del tutor'
    STUDENT_ID_FRONT = 'STUDENT_ID_FRONT', 'Identificacion estudiante - frente'
    STUDENT_ID_BACK = 'STUDENT_ID_BACK', 'Identificacion estudiante - reverso'
    GUARDIAN_ID_FRONT = 'GUARDIAN_ID_FRONT', 'Identificacion tutor - frente'
    GUARDIAN_ID_BACK = 'GUARDIAN_ID_BACK', 'Identificacion tutor - reverso'
    INCOME_CERTIFICATE = 'INCOME_CERTIFICATE', 'Certificado de ingresos'
    ENROLLMENT_EVIDENCE = 'ENROLLMENT_EVIDENCE', 'Evidencia de matricula'


class EstadoEntregaCorreoSolicitud(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente'
    SENDING = 'SENDING', 'En envio'
    SENT = 'SENT', 'Enviado'
    FAILED = 'FAILED', 'Fallido'


class EstadoOutboxCorreoEducativo(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente'
    SENDING = 'SENDING', 'En envio'
    RETRYING = 'RETRYING', 'Pendiente de reintento'
    SENT = 'SENT', 'Enviado'
    FAILED = 'FAILED', 'Fallido'
    AMBIGUOUS = 'AMBIGUOUS', 'Entrega ambigua'
    SUPERSEDED = 'SUPERSEDED', 'Aviso sustituido sin envio'


class TipoEventoCorreoEducativo(models.TextChoices):
    CONTRACTUAL_PLAN_AVAILABLE = 'CONTRACTUAL_PLAN_AVAILABLE', 'Plan contractual disponible'
    BREB_REPORT_RECEIVED = 'BREB_REPORT_RECEIVED', 'Reporte BRE-B recibido'
    BREB_INCOME_CONFIRMED = 'BREB_INCOME_CONFIRMED', 'Ingreso BRE-B confirmado'
    BREB_PAYMENT_APPLIED = 'BREB_PAYMENT_APPLIED', 'Pago BRE-B aplicado'
    INITIAL_INVITATION = 'INITIAL_INVITATION', 'Invitacion inicial'
    INVITATION_REISSUE = 'INVITATION_REISSUE', 'Reemision de invitacion'
    CONTINUATION_REMINDER_1H = (
        'CONTINUATION_REMINDER_1H',
        'Recordatorio de continuacion 1 hora',
    )
    CONTINUATION_REMINDER_6H = (
        'CONTINUATION_REMINDER_6H',
        'Recordatorio de continuacion 6 horas',
    )
    CONTINUATION_REMINDER_24H = (
        'CONTINUATION_REMINDER_24H',
        'Recordatorio de continuacion 24 horas',
    )
    CONTINUATION_REMINDER_48H = (
        'CONTINUATION_REMINDER_48H',
        'Recordatorio de continuacion 48 horas',
    )
    NEW_APPLICATION_INTERNAL = (
        'NEW_APPLICATION_INTERNAL',
        'Nueva solicitud para operaciones',
    )
    MOBILE_CAPTURE_LINK = 'MOBILE_CAPTURE_LINK', 'Enlace de captura movil'
    DOSSIER_RECEIVED = 'DOSSIER_RECEIVED', 'Expediente recibido'
    REVIEW_DECISION = 'REVIEW_DECISION', 'Decision de revision'
    AUTOMATIC_CORRECTION = 'AUTOMATIC_CORRECTION', 'Correccion automatica'
    AUTOMATIC_CONTINUATION = (
        'AUTOMATIC_CONTINUATION',
        'Continuacion automatica',
    )
    INSTITUTIONAL_CORRECTION = 'INSTITUTIONAL_CORRECTION', 'Copia institucional de corrección'
    AUDIT_COPY = 'AUDIT_COPY', 'Copia de auditoria'
    INSTITUTIONAL_INITIAL_NOTIFICATION = (
        'INSTITUTIONAL_INITIAL_NOTIFICATION',
        'Notificacion institucional de invitacion inicial',
    )


class CodigoMensajeCorreoEducativo(models.TextChoices):
    CONTRACTUAL_PLAN_AVAILABLE = 'CONTRACTUAL_PLAN_AVAILABLE', 'Plan contractual disponible'
    BREB_REPORT_RECEIVED = 'BREB_REPORT_RECEIVED', 'Reporte BRE-B recibido'
    BREB_INCOME_CONFIRMED = 'BREB_INCOME_CONFIRMED', 'Ingreso BRE-B confirmado'
    BREB_PAYMENT_APPLIED = 'BREB_PAYMENT_APPLIED', 'Pago BRE-B aplicado'
    INVITATION = 'INVITATION', 'Invitacion de continuacion'
    NEW_APPLICATION_INTERNAL = (
        'NEW_APPLICATION_INTERNAL',
        'Nueva solicitud para operaciones',
    )
    MOBILE_CAPTURE = 'MOBILE_CAPTURE', 'Captura movil'
    DOSSIER_RECEIVED = 'DOSSIER_RECEIVED', 'Expediente recibido'
    REVIEW_DECISION = 'REVIEW_DECISION', 'Decision de revision'
    AUTOMATIC_CORRECTION = 'AUTOMATIC_CORRECTION', 'Correccion automatica'
    AUTOMATIC_CONTINUATION = (
        'AUTOMATIC_CONTINUATION',
        'Continuacion automatica',
    )
    INSTITUTIONAL_CORRECTION = 'INSTITUTIONAL_CORRECTION', 'Copia institucional de corrección'
    AUDIT_COPY = 'AUDIT_COPY', 'Copia de auditoria'
    INSTITUTIONAL_INITIAL_NOTIFICATION = (
        'INSTITUTIONAL_INITIAL_NOTIFICATION',
        'Notificacion institucional de invitacion inicial',
    )


class EstadoPublicoSolicitud(models.TextChoices):
    RECEIVED = 'RECEIVED', 'Recibida'
    ACTION_REQUIRED = 'ACTION_REQUIRED', 'Requiere accion del solicitante'
    UNDER_REVIEW = 'UNDER_REVIEW', 'En revision'
    APPROVED = 'APPROVED', 'Aprobada; curso autorizado'
    REJECTED = 'REJECTED', 'Rechazada'
    CANCELLED = 'CANCELLED', 'Cancelada'


class TipoArtefactoContractualEducativo(models.TextChoices):
    PROMISSORY_NOTE = 'PROMISSORY_NOTE', 'Pagare educativo'
    ENROLLMENT_FORM = 'ENROLLMENT_FORM', 'Ficha de matricula'


class EstadoArtefactoContractualEducativo(models.TextChoices):
    GENERATED = 'GENERATED', 'Generado'
    SENT_FOR_SIGNATURE = 'SENT_FOR_SIGNATURE', 'Enviado a firma'
    SIGNED = 'SIGNED', 'Firmado'
    CANCELLED = 'CANCELLED', 'Cancelado'


class EstadoProcesoFirmaEducativa(models.TextChoices):
    PENDING = 'PENDING', 'Pendiente de envio'
    SENDING = 'SENDING', 'Enviando'
    SENT = 'SENT', 'Pendiente de firma'
    SIGNED = 'SIGNED', 'Firmado'
    REFUSED = 'REFUSED', 'Firma rechazada'
    FAILED = 'FAILED', 'Envio fallido'
    CANCELLED = 'CANCELLED', 'Cancelado'
    EXPIRED = 'EXPIRED', 'Vencido'


class EstadoEventoWebhookFirmaEducativa(models.TextChoices):
    RECEIVED = 'RECEIVED', 'Recibido'
    PROCESSED = 'PROCESSED', 'Procesado'
    IGNORED = 'IGNORED', 'Ignorado'
    RETRYABLE_ERROR = 'RETRYABLE_ERROR', 'Fallo recuperable'


class EstadoProcesoAutomatizacionEducativa(models.TextChoices):
    QUEUED = 'QUEUED', 'En cola'
    RUNNING = 'RUNNING', 'En ejecucion'
    RETRYING = 'RETRYING', 'Pendiente de reintento'
    CORRECTION_REQUIRED = 'CORRECTION_REQUIRED', 'Correccion requerida'
    MANUAL_EXCEPTION = 'MANUAL_EXCEPTION', 'Excepcion manual'
    PENDING_SIGNATURE = 'PENDING_SIGNATURE', 'Pendiente de firma'
    COMPLETED = 'COMPLETED', 'Completado'
    FAILED = 'FAILED', 'Fallido'


class EtapaAutomatizacionEducativa(models.TextChoices):
    SECURITY_SCAN = 'SECURITY_SCAN', 'Escaneo de seguridad'
    DOCUMENT_VALIDATION = 'DOCUMENT_VALIDATION', 'Validacion documental'
    DECISION = 'DECISION', 'Decision automatica'
    FINANCIAL_SNAPSHOT = 'FINANCIAL_SNAPSHOT', 'Fotografia financiera'
    CONTRACT_GENERATION = 'CONTRACT_GENERATION', 'Generacion contractual'
    SIGNATURE_SEND = 'SIGNATURE_SEND', 'Envio a firma'
    WAITING_SIGNATURE = 'WAITING_SIGNATURE', 'Espera de firma'
    COMPLETED = 'COMPLETED', 'Proceso completado'


class CodigoRazonAutomatizacionEducativa(models.TextChoices):
    ENROLLMENT_ANNEX_NOT_READY = 'ENROLLMENT_ANNEX_NOT_READY', 'Anexo institucional no configurado o pendiente de revision'
    ENROLLMENT_ANNEX_GENERATION_FAILED = 'ENROLLMENT_ANNEX_GENERATION_FAILED', 'Fallo generando el anexo institucional'
    CONTRACT_FILE_INTEGRITY_FAILED = 'CONTRACT_FILE_INTEGRITY_FAILED', 'Integridad del paquete contractual no verificada'
    SECURITY_SCAN_COMPLETED = 'SECURITY_SCAN_COMPLETED', 'Escaneo completado'
    MALWARE_DETECTED = 'MALWARE_DETECTED', 'Amenaza detectada'
    SECURITY_SCAN_TEMPORARY_ERROR = (
        'SECURITY_SCAN_TEMPORARY_ERROR',
        'Fallo temporal de escaneo',
    )
    DOCUMENT_VALIDATION_COMPLETED = (
        'DOCUMENT_VALIDATION_COMPLETED',
        'Validacion documental completada',
    )
    DOCUMENT_AI_TEMPORARY_ERROR = (
        'DOCUMENT_AI_TEMPORARY_ERROR',
        'Fallo temporal de IA',
    )
    DOCUMENT_CONTENT_TEMPORARY_ERROR = (
        'DOCUMENT_CONTENT_TEMPORARY_ERROR',
        'Fallo temporal procesando contenido',
    )
    DOCUMENT_CONTENT_PERMANENT_ERROR = (
        'DOCUMENT_CONTENT_PERMANENT_ERROR',
        'Fallo permanente procesando contenido',
    )
    DOCUMENT_CORRECTION_REQUIRED = (
        'DOCUMENT_CORRECTION_REQUIRED',
        'Correccion documental requerida',
    )
    PDF_CONTENT_PROCESSING_REQUIRED = (
        'PDF_CONTENT_PROCESSING_REQUIRED',
        'Procesamiento de contenido PDF requerido',
    )
    DOCUMENT_VALIDATION_INCONCLUSIVE = (
        'DOCUMENT_VALIDATION_INCONCLUSIVE',
        'Validacion documental inconclusa',
    )
    DOCUMENT_RESULT_NOT_CONCLUSIVE = (
        'DOCUMENT_RESULT_NOT_CONCLUSIVE',
        'Resultado documental no concluyente',
    )
    AUTOMATIC_DECISION_CONTINUE = (
        'AUTOMATIC_DECISION_CONTINUE',
        'Decision automatica permite continuar',
    )
    FINANCIAL_SNAPSHOT_LOCKED = (
        'FINANCIAL_SNAPSHOT_LOCKED',
        'Fotografia financiera bloqueada',
    )
    CONTRACTS_GENERATED = 'CONTRACTS_GENERATED', 'Contratos generados'
    CURRENT_TERMS_REQUIRED = (
        'CURRENT_TERMS_REQUIRED',
        'Aceptacion de terminos vigentes requerida',
    )
    LEGAL_TERMS_NOT_READY = (
        'LEGAL_TERMS_NOT_READY',
        'Textos juridicos vigentes no disponibles',
    )
    SANDBOX_APPLICATION_CANCELLED = (
        'SANDBOX_APPLICATION_CANCELLED',
        'Solicitud Sandbox cancelada operativamente',
    )
    PENDING_SIGNATURE = 'PENDING_SIGNATURE', 'Pendiente de firma'
    SIGNATURE_SEND_AMBIGUOUS = (
        'SIGNATURE_SEND_AMBIGUOUS',
        'Envio a firma ambiguo',
    )
    SIGNATURE_SEND_RETRY_REQUIRED = (
        'SIGNATURE_SEND_RETRY_REQUIRED',
        'Reintento de firma requerido',
    )
    SIGNED_WEBHOOK_CONFIRMED = (
        'SIGNED_WEBHOOK_CONFIRMED',
        'Webhook firmado confirmado',
    )
    SIGNATURE_REFUSED = 'SIGNATURE_REFUSED', 'Firma rechazada'
    SIGNATURE_CANCELLED = 'SIGNATURE_CANCELLED', 'Firma cancelada'
    SIGNATURE_EXPIRED = 'SIGNATURE_EXPIRED', 'Firma vencida'
    LEASE_EXPIRED = 'LEASE_EXPIRED', 'Lease vencido'
    MAX_ATTEMPTS_EXCEEDED = (
        'MAX_ATTEMPTS_EXCEEDED',
        'Intentos agotados',
    )
    SCANNER_TIMEOUT = 'SCANNER_TIMEOUT', 'Timeout del escaner'
    SCANNER_UNAVAILABLE = 'SCANNER_UNAVAILABLE', 'Escaner no disponible'
    PROVIDER_TIMEOUT = 'PROVIDER_TIMEOUT', 'Timeout del proveedor'
    PROVIDER_ERROR = 'PROVIDER_ERROR', 'Error temporal del proveedor'
    SIGNED_FILE_RECOVERY_FAILED = (
        'SIGNED_FILE_RECOVERY_FAILED',
        'Fallo recuperando archivo firmado',
    )
    SIGNATURE_SEND_NOT_CONFIRMED = (
        'SIGNATURE_SEND_NOT_CONFIRMED',
        'Envio de firma no confirmado',
    )
    INTERNAL_ERROR = 'INTERNAL_ERROR', 'Error interno controlado'


class EstadoVersionTerminos(models.TextChoices):
    DRAFT = 'DRAFT', 'Borrador'
    PUBLISHED = 'PUBLISHED', 'Publicada'
    RETIRED = 'RETIRED', 'Retirada'
