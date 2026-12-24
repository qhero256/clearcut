# Seguridad de ClearCut

Regla del proyecto: **LOS ÚLTIMOS Y MÁS ALTOS ESTÁNDARES DE SEGURIDAD Y CIBERSEGURIDAD QUE EXISTEN A HOY.** En una app de
escritorio eso significa: no ejecutar nada que no se haya comprobado, dependencias al día, nada de órdenes de shell
armadas con texto, temporales privados y desconfiar de los archivos que vienen de otros.

## Normas de referencia

- NIST SP 800-218 (SSDF) y OpenSSF: cadena de suministro (versiones fijadas, sumas, dependencias al día).
- CWE-494 (código descargado sin comprobar), CWE-78 (inyección de órdenes), CWE-22 (rutas fuera de la carpeta al extraer),
  CWE-377 (temporales inseguros), CWE-502 (abrir datos que ejecutan código).

## Lo que cumple la v5.1 (revisado en el código, 2026-12-24)

- **Sin inyección de órdenes**: ningún `shell=True`, `os.system` ni `os.popen`; `subprocess` siempre con listas (dos excepciones en
  Windows, con la ruta entre comillas o en una variable: señalar un archivo en el explorador y borrar al desinstalar).
- **Nada que esté junto al video se ejecuta** (CWE-427): en Windows la app trabaja desde `%SystemRoot%` (`main.py`).
- **Todo lo que se descarga está fijado por versión y SHA-256**, y solo por https (también si el servidor redirige):
  - `uv`, que prepara Python: suma en `ClearCut.sh` y `core/preparar.ps1`.
  - Paquetes de Python: `AutoSuite/requirements/*.txt`, con `pip --require-hashes --only-binary=:all:` (no se compila ni se
    ejecuta nada al instalar).
  - Limpiador de voz y modelos de IA: tamaño y suma en `core/components.py` y `modules/power/__init__.py`. Los modelos son
    ONNX y CTranslate2: datos, no código (nada de `pickle`).
- **Dependencias vigiladas**: `python3 scripts/revisar_dependencias.py` pregunta a OSV por los 56 paquetes fijados y falla si hay un aviso sin revisar o si uno ya revisado tiene por fin arreglo. GitHub lo pasa en cada cambio y cada lunes. El 2026-12-22 solo hay uno: Pillow 13.0.0 (CVE-2026-137940, publicado ese
  día y sin versión arreglada). Es de `ImageMath`, que ClearCut no usa; el script falla si algún día se usa.
- **Proyectos de otras personas** (`.clearcut`): JSON con campos conocidos, tipos y límites; 50 MB y 50.000 clips como mucho
  (`studio/model.py`, `from_dict`). Solo admite rutas de este equipo. Una carpeta de red (en Windows, abrirla manda la
  contraseña cifrada del usuario a ese equipo) se pregunta antes la primera vez, escrita como sea: `\\`, `//` o mezcladas
  (`model.server`, `Strangers`). Los nombres de archivos ajenos se muestran como texto, nunca como HTML (`style.plain`). Una lista
  (`.m3u8`, `ffconcat`) con direcciones de internet tampoco sale a la red: `test_media_never_goes_to_the_network` lo mide.
- **Instalación que no se queda rota**: una sola a la vez (candado) y, si un paquete está dañado, se vuelve a poner con su suma
  comprobada (`core/setup.py`). Las descargas a medias se borran.
- **Extracción segura**: `core/components.unzip` rechaza el zip entero si algún nombre se sale de la carpeta.
- **Subtítulos de fuera** (`modules/power/subs.py`): se leen como mucho 5 MB y sin patrones que se atasquen; un archivo hecho a mala
  idea no congela la ventana. Sus marcas se quitan y el texto se dibuja, nunca se interpreta.
- **Temporales privados**: `mkstemp`/`mkdtemp` siempre; la carpeta de la sesión se borra al cerrar.
- **Una sola ventana**: el aviso entre copias va por un canal que solo admite al mismo usuario (`UserAccessOption`).
- **Los programas viven en la carpeta del usuario**, no dentro de la del programa: nadie más puede plantar ahí un `ffmpeg`.
- **Privacidad**: sin cuentas, sin estadísticas, sin telemetría. Solo se conecta para descargar lo que pide el usuario y, si él conecta
  una IA, para hablar con ese servicio al pulsar. El video y la voz no salen del equipo.
- **Editar con una IA de fuera** (OWASP LLM01, instrucciones coladas; LLM02, datos que se escapan; LLM05 y LLM06, fiarse de lo que contesta):
  - *Clave* (`core/vault.py`): en el llavero del sistema, nunca en `settings.json` ni en un registro. Sin llavero, dura hasta cerrar la app.
    Desinstalar la borra. Si el servicio la repite al contestar, se tapa.
  - *Conexión* (`modules/llm.py`): https siempre (http solo a este equipo), certificados comprobados, sin seguir desvíos, 8 MB como mucho y
    cancelable.
  - *Lo que contesta* (`studio/plan.py`): es texto que se lee como JSON, nunca código ni órdenes. Lista cerrada de cambios, con sus
    propiedades y límites; lo que no encaja se descarta. No puede dar rutas: solo el número de un archivo de la biblioteca.
  - *Quién decide*: la persona ve los cambios, desmarca los que no quiera y con un Ctrl+Z los deshace todos.
  - *Qué se envía*: nombres (sin sus carpetas), tiempos, ajustes y textos. Imágenes pequeñas solo si se activa. La ventana lo dice antes.
- Sin permisos de administrador en ningún momento. Sin secretos en el código ni en `Legacy/*.ipynb`.
- **Instalar y quitar con una orden** (`install.*`, `uninstall.*`): https, versión y SHA-256 fijados en el propio guion, sin permisos
  de administrador, y todo dentro de una función (una descarga cortada no ejecuta nada a medias).
- **GitHub**: acciones fijadas por SHA, permisos de solo lectura y sin credenciales guardadas; cada cambio y cada lunes se instala, se
  prueba y se quita en Windows, macOS y Linux.

Pruebas que lo vigilan: `tests/test_ai.py` (la clave, la conexión y lo que puede pedir una IA), `tests/test_core.py` (descargas, sumas, http rechazado, zip con trampa), `tests/test_model.py`
(proyectos dañados) y `tests/test_legal.py` (nada sin acreditar).

## Lo que falta

1. **Bajo · los lanzadores y la app no van firmados.** Windows (SmartScreen) y macOS (Gatekeeper) avisan la primera vez. Firmar
   cuesta dinero al año (certificado de Windows, cuenta de Apple).
2. **Rutina · `scripts/revisar_dependencias.py`** al cerrar cada versión, y subir lo que haga falta con
   `scripts/fijar_versiones.py`. Cuando Pillow saque la versión que arregla el aviso de arriba, el control falla y dice a cuál subir.
