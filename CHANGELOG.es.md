# Registro de cambios

Las mismas entradas que `CHANGELOG.md`, en español: cada versión, su fecha y lo que cambió en lo que ve o hace quien usa Tabris, en sus palabras, sin nada interno ni ids de defectos. La más nueva arriba. Empieza en `v0.2.3`; lo anterior está solo en inglés.

## [v0.4.3] — 2026-12-22

### Cambiado
- Antes de responder, Tabris lee cada mensaje con un servicio al que le pide no guardarlo; Gemini, de Google, ya no recibe tus mensajes.

### Corregido
- Si le pides algo para una hora futura, como las noticias de la semana cada lunes, Tabris ya no lo busca ni lo responde en ese momento.

## [v0.4.2] — 2026-12-22

### Agregado
- Un recordatorio puede repetirse cada minuto, hasta 60 veces al día.
- Puedes pedir un recordatorio cada tantos minutos un número de veces, sin hora de fin.

### Cambiado
- Si le pides que escriba algo a una hora, Tabris ahora dice que todavía no puede y te ofrece un recordatorio para pedírselo en ese momento, que solo programa cuando aceptas.

### Corregido
- Al pedir de nuevo un recordatorio que se repite, la confirmación dice lo que queda y su último día correcto.
- Un recordatorio ya no se repite cuando falla guardarlo.
- Con muchos datos guardados, Tabris tiene presentes más de ellos en cada mensaje, así que ya no olvida preferencias que le contaste hace tiempo.

## [v0.4.1] — 2026-12-20

### Cambiado
- Durante una prueba, Claude (Sonnet 5.5) responde las conversaciones cotidianas, y DeepSeek responde cuando Claude no puede.

## [v0.4.0] — 2026-12-16

### Agregado
- Un recordatorio puede repetirse cada tantos minutos entre dos horas.

## [v0.3.0] — 2026-12-16

### Agregado
- Puedes pedirle a Tabris que te recuerde algo en una fecha y hora.
- En Discord, Tabris te escribe el recordatorio a su hora, o apenas vuelva si estaba fuera de servicio.
- En la línea de comandos, un recordatorio que ya llegó a su hora se muestra antes de tu siguiente mensaje.
- Los recordatorios pueden repetirse todos los días o en los días de la semana que elijas, hasta una fecha o un número de veces.
- Puedes pedirle a Tabris tus recordatorios pendientes y cancelar cualquiera.

## [v0.2.10] — 2026-12-14

### Cambiado
- Tabris ahora trae a cada conversación solo lo que sabe de ti que tiene que ver con lo que dices.

## [v0.2.9] — 2026-12-13

### Corregido
- Una pasada de memoria cuya respuesta nombraba un id malformado ya no pierde todos los hechos de la tanda: ese id se descarta y el resto se guarda (DEF-25).
- Preguntar qué recuerda Tabris muestra la lista aunque el modelo olvide dónde ponerla: se le pide una vez más y, si vuelve a olvidarlo, la lista va antes de su párrafo de cierre (DEF-29).

## [v0.2.8] — 2026-12-13

### Cambiado
- Lo que Tabris aprende de ti se guarda como hechos cortos, un tema cada uno, leídos de tus mensajes y de los primeros 500 caracteres de sus respuestas; un hecho viejo se reemplaza solo cuando lo contradices, y la exportación de tus datos muestra qué hecho lo reemplazó, cuándo y el mensaje que lo dijo. La memoria prueba ahora `deepseek:deepseek-chat`, luego `thinkingmachines/inkling-2-small`, luego `openai/gpt-6-luna` (`z-ai/glm-5.2` sale), y una pasada puede agregar hasta 10 hechos.

## [v0.2.7] — 2026-12-04

### Agregado
- Tabris busca en la conversación que tuvo contigo, por palabras o por fecha —tus mensajes y sus respuestas, dentro de los días que guarda— y responde a partir de un mensaje que ya no tiene a la vista; lo que devuelve la búsqueda se lee como dato. Una pregunta sobre lo que hablaron, aunque nombre un día, ya no dispara una búsqueda en internet.

### Cambiado
- Nuevas cadenas de modelos (item 60): las imágenes las lee primero `openai/gpt-6-luna`, porque `openai/gpt-5-nano` se retira el 2026-12-11; `openai/gpt-oss-120b` sale de todos los roles, por haber obedecido instrucciones inyectadas en el contenido que leía; `code` empieza por `openai/gpt-6-luna`, luego `deepseek/deepseek-v4.1-flash-1017`, `z-ai/glm-5.3` y `deepseek:deepseek-chat`; `general` pasa a `tencent/hy4-flash` y luego a `z-ai/glm-5.3` cuando falla el primero; `memory` pasa a `openai/gpt-6-luna`.
- Las llamadas a través de OpenRouter rechazan a los proveedores que guardan los mensajes o entrenan con ellos y a los que sirven por debajo de fp8, y prueban primero el más barato de los que quedan.
- Tabris no arranca si no puede leer las tablas de zonas horarias del sistema (`tzdata`), en lugar de pedirle la ciudad para siempre a cada persona nueva.

### Corregido
- Una ciudad se guarda solo con un país reconocido y una zona horaria de ese país, al registrarse y al cambiar el perfil; si no, Tabris pregunta el país (y el estado o la provincia cuando el país tiene varias zonas horarias), y si esa respuesta tampoco alcanza pide ciudad, región y país juntos, con otras palabras, en lugar de repetir la primera pregunta. Si las tablas de zonas horarias del sistema no se pueden leer, también se vuelve a preguntar.

## [v0.2.6] — 2026-12-01

### Agregado
- `tools/remote.sh` despliega una etiqueta desde la estación de trabajo por SSH: `TABRIS_DEPLOY_HOST=<host ssh> tools/remote.sh <etiqueta>`.

### Cambiado
- El script de despliegue compara el servidor con `TABRIS_PRODUCTION_HOST` del archivo de claves, en lugar de un nombre escrito en el script; esa línea se agrega a mano en `/opt/tabris/tabris.env` antes de desplegar esta versión, o el despliegue se rechaza.
- Los modelos de cada rol y de la transcripción se leen de `models.toml` al arrancar; Tabris no arranca si ese archivo falta o está incompleto.

### Quitado
- `bytedance-seed/seed-1.6-flash`, el tercer modelo del rol de imágenes, desapareció del catálogo de OpenRouter; las imágenes quedan con dos modelos, y un turno falla cuando ninguno de los dos está disponible.

## [v0.2.5] — 2026-11-29

### Cambiado
- La copia de seguridad diaria también deja sus copias en `/srv/backups/tabris`, accesible solo para la cuenta que las saca del servidor; la unidad se reinstala a mano una vez, porque `deploy.sh` no instala unidades.

### Corregido
- Una foto de más de 5 MB enviada por Discord se reduce en lugar de rechazarse, hasta los 10 MB de Discord; un archivo que no es una imagen legible recibe su propia respuesta; cada rechazo queda en el registro con su motivo, tamaño y tipo declarado.

## [v0.2.4] — 2026-11-28

### Cambiado
- Un mensaje largo ya no saca de la vista de Tabris el resto de la conversación reciente: un mensaje anterior se envía al modelo con sus primeros 10.000 caracteres, marcado como cortado, mientras que la última respuesta de Tabris se envía entera. Lo guardado nunca se corta.

### Corregido
- Un turno que sigue buscando ahora responde después de cuatro búsquedas con lo que encontró, y dice en una frase lo que no pudo encontrar (DEF-22). Un turno que sigue leyendo páginas, o llamando a cualquier otra herramienta, también recibe una respuesta en su última ronda en lugar de "ocurrió un error".
- La marca que le dice al modelo que un mensaje anterior fue cortado nunca aparece en una respuesta: se quita antes de guardar o enviar la respuesta. Un enlace que estaba en la parte cortada de un mensaje anterior sigue contando como uno que la conversación ya tenía.

## [v0.2.3] — 2026-11-28

### Corregido
- Un mensaje con una imagen ya no termina en "ocurrió un error" cuando el modelo pide una búsqueda con un argumento que la búsqueda no acepta: el argumento sobrante se descarta y la búsqueda se hace. Una llamada a una herramienta que no puede ejecutarse vuelve al modelo para que la corrija (DEF-20).
- Un modelo que pide dos veces en un turno una llamada a una herramienta que no puede ejecutarse pierde las herramientas en ese turno y responde con lo que tiene, diciendo lo que no pudo consultar, en lugar de que el turno termine en "ocurrió un error" (DEF-20). Cuando la pregunta pedía un valor que puede haber cambiado, como una tasa o un precio, se le pide una vez más que responda sin ese valor; si la respuesta vuelve igual, se muestra el aviso habitual de que el valor no pudo comprobarse (DEF-20).
- Una frase interna sobre una llamada a una herramienta que no pudo ejecutarse ya no aparece en una respuesta: se quita antes de guardar o enviar la respuesta (DEF-20).
- Cuando ningún modelo deja algo que mostrar, la respuesta es "No pude responder esta vez. Inténtalo de nuevo." en lugar de "Ocurrió un error", y el turno no deja nada en el historial (DEF-21). Si el turno ya había hecho algo, como guardar un dato, la respuesta lo dice después de esa frase (DEF-21).
- Cuando un modelo responde sin nada, Tabris pasa al siguiente modelo, que escribe la respuesta a partir de las búsquedas ya hechas, en lugar de mostrar el mensaje de error (DEF-21).
