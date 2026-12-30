# Seguridad

## Versiones con soporte

Se corrige la última versión publicada de la serie 1.x.

## Cómo avisar de una vulnerabilidad

Usa **Security → Report a vulnerability** en GitHub para enviar un aviso privado. Si no aparece el botón, abre una incidencia que solo diga que quieres comunicar un problema de seguridad, sin detalles, y se te dará un canal privado.

No adjuntes fotografías de personas, bases de datos ni datos faciales. Basta con imágenes sintéticas y los pasos para reproducirlo.

## Modelo de amenazas

RaceFinder es una aplicación local para una sola persona. No tiene autenticación.

| Protege frente a | Cómo |
| --- | --- |
| Otras páginas web abiertas en el mismo navegador | Validación de `Host` y `Origin`, CORS limitado y cabeceras contra incrustación. |
| Archivos de imagen inválidos o demasiado grandes | Validación de formato con Pillow y límites de tamaño y píxeles. |
| Equipos de la red que intenten usar carpetas del anfitrión | El selector, la importación por carpeta y el guardado en carpeta solo se aceptan desde el propio equipo. |

**No protege** frente a quien tenga acceso al equipo, ni frente a las personas de tu red mientras uses `--network`: pueden ver, descargar, modificar y borrar la biblioteca. No publiques RaceFinder en internet.

La biblioteca y los vectores faciales se guardan sin cifrar. Usa cifrado de disco si el equipo puede perderse.
