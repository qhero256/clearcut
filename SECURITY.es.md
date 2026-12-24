# Política de seguridad

🇬🇧 [English](SECURITY.md) · 🇪🇸 **Español**

ClearCut abre archivos que vienen de otras personas y descarga programas que después se ejecutan en tu equipo. En caso de duda, gana
la opción más segura.

## Avisar de un problema

Por favor, **no abras una incidencia pública** para un fallo de seguridad. Usa el botón **Report a vulnerability** de la pestaña
*Security* de este repositorio. Cuenta qué hiciste, qué pasó y, si puedes, adjunta un ejemplo. Tendrás respuesta en una semana, y lo
que se confirme se arregla antes que cualquier novedad. Solo recibe arreglos la última versión.

## De qué protege

| Quién | Qué querría | Qué se lo impide |
|---|---|---|
| Una descarga manipulada | Ejecutar otra cosa en tu equipo | Solo HTTPS, también si el servidor redirige; versión exacta, tamaño y SHA-256 escritos en el código para Python, cada paquete, el limpiador de voz y cada modelo de IA; al instalar no se compila ni se ejecuta nada |
| Un proyecto (`.clearcut`) que te mandan | Leer archivos, conectarse a su equipo o congelar la app | Son datos con campos, tipos y límites conocidos, nunca código. Las carpetas de red se preguntan antes |
| Un video, una lista o unos subtítulos | Salir a internet, congelar la ventana o ejecutar algo | Las listas con direcciones de internet se rechazan; hay límites de tamaño; el texto se dibuja, nunca se interpreta |
| Un ZIP con nombres tramposos | Escribir fuera de su carpeta | Se rechaza el ZIP entero |
| Un archivo con un nombre raro | Colar órdenes | No se usa ninguna consola: cada programa recibe sus datos como una lista |
| Una IA que conectes, o un texto de tu proyecto escrito para engañarla | Cambiar más de lo que pediste o leer tus archivos | Solo puede proponer cambios de una lista cerrada, revisados uno a uno, y no se hace nada hasta que aceptas; no puede nombrar archivos de fuera de la biblioteca del proyecto |
| Quien busque tu clave de la IA | Leerla de un archivo o hacer que se envíe a otro sitio | Se guarda en el llavero del sistema, nunca en un archivo; solo viaja por HTTPS al servicio que elegiste, sin seguir desvíos |
| Otra persona con cuenta en el mismo equipo | Plantar un programa o leer tus temporales | Todo vive en tu carpeta de usuario, y las carpetas temporales son privadas |

## Reglas de diseño

- Nunca pide permisos de administrador. Sin cuentas, estadísticas ni telemetría: tu video, tu voz y tus fotos no salen del equipo.
  La única excepción es «Editar con IA», y solo si conectas una: la ventana dice qué se envía y a quién.
- Los modelos de IA son datos (ONNX, CTranslate2), nunca `pickle`.
- Cada lunes, y con cada cambio, las dependencias fijadas se comparan con la base de fallos conocidos [OSV](https://osv.dev).
- Desinstalar borra solo lo que creó ClearCut.

**Límite conocido:** el programa no va firmado con un certificado de pago, así que Windows y macOS avisan la primera vez si descargas
el ZIP. Descárgalo solo desde esta página.

La revisión completa: [docs/SEGURIDAD.md](docs/SEGURIDAD.md).
