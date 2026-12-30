# MemeCode 0.1.0

Asistente para Linux escrito en Memingo. Usa Memingo y MGOA 1.0.0-alpha.6 de la rama v1-runtime, Git, curl 8.3+, utilidades POSIX y opcionalmente Tk, gh o NELRoot. El intérprete 0.5 no proporciona las API necesarias.

```sh
mgoa install-app memecode
memecode help
memecode models
memecode use ollama qwen2.5-coder:1.5b
memecode read src/main.mgo
memecode "Explica la función principal"
memecode review "Busca errores en los archivos adjuntos"
memecode edit "Corrige el primer error"
memecode preview
memecode check
# Tras revisar el diff
memecode apply
memecode diff
```

Ejecuta desde la raíz del repositorio. Ollama debe estar activo y el modelo instalado. Usa memecode sin argumentos para la terminal interactiva (120 s de espera por línea) o memecode gui para la ventana de escritorio. En ambas usa ask seguido del mensaje. Los comandos internos se separan por espacios sin interpretar comillas. La ventana espera mientras trabaja el proveedor.

## Proveedores

models enumera perfiles, no modelos descargados. use cambia de modelo y borra la sesión. switch conserva el historial y adjuntos para el proveedor nuevo y descarta el parche. Ambos reciben proveedor e identificador de modelo. login indica el nombre de la variable de entorno de la clave, sin iniciar OAuth. Ejemplo de variable para qwen (DashScope internacional) MEMECODE_QWEN_KEY. Para openrouter, huggingface, horde, ollama, llama, custom y memer se usa el mismo patrón MEMECODE_PROVEEDOR_KEY en mayúsculas. horde permite acceso anónimo. custom requiere MEMECODE_URL y memer requiere MEMER_URL, apuntando a un servidor compatible con Chat Completions, incluida la ruta /v1. No carga pesos Memer directamente. Cada review lanza dos solicitudes en paralelo. Los servicios externos tienen sus propias cuotas.

## Datos y acciones

read adjunta hasta 10000 bytes por archivo, máximo 32000 caracteres en total. context permite inspeccionar los adjuntos. Las consultas envían esos datos y hasta seis intercambios al proveedor. No adjuntes secretos. resume muestra la sesión local por directorio. clear borra historial, adjuntos y parche. La sesión se guarda sin cifrar en el almacenamiento privado de Memingo. Evita sesiones simultáneas sobre el mismo directorio.

fix ejecuta la prueba indicada y, si falla, envía hasta 8000 caracteres de salida para pedir un parche. Ejemplo de uso con fix cargo test. Revisa el diff y ejecuta apply y las pruebas de nuevo. Git valida el parche antes de aplicarlo. El modelo no puede ejecutar comandos por sí mismo. run ejecuta argumentos con tus permisos en el host. nel pasa el comando a nelroot env exec para un entorno existente, sin sincronizar archivos ni garantizar aislamiento adicional.

init crea un repositorio local. commit confirma los cambios ya preparados. repo crea un repositorio privado y pr abre un borrador en una rama publicada mediante gh autenticado. Estos comandos actúan inmediatamente. Usa solo proyectos y comandos de confianza.
