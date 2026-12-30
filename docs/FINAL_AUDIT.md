# Auditoría previa a la 1.0.0

Diagnóstico del estado de partida y plan seguido. Los resultados de las pruebas están en el [informe de validación](VALIDATION_REPORT.md).

## Estado de partida

- `main` y `origin/main` en `4e24b1b`, con la CI en verde.
- `fix/borrado-origen-contadores` (`b2b1fa5`, PR #1 abierta): un commit sobre `main`, CI en verde. Incluido en esta release.
- `feature/performance-v2`: mismo commit, con Performance V2 sin confirmar. Incluido.
- `feature/native-engine`: ocho commits locales con un motor Rust/Burn experimental. **No se integra** ni se publica; la rama se conserva.
- Sin tags ni releases. Sin incidencias abiertas. CodeQL y secret scanning activos; Dependabot security updates desactivado.
- `data/`, `data_bench/`, modelos y configuración local, fuera de Git. No se han encontrado bases de datos, imágenes personales ni secretos en el historial de nombres de archivo.
- Línea base: 132 pruebas de backend pasaban y 2 fallaban según el directorio desde el que se lanzaran.

## Problemas encontrados

| Gravedad | Problema | Resolución |
| --- | --- | --- |
| Crítica | `--network` servía archivos del repositorio, incluida la biblioteca, a cualquiera de la red (reproducido con un archivo señuelo). | Interfaz compilada en red y `server.fs` restringido. |
| Alta | Desde la red se podían importar, leer y escribir carpetas del anfitrión. | Restringido al propio equipo. |
| Alta | DirectML se quedaba colgado con varios trabajadores (reproducido). | Turno único de inferencia. |
| Alta | La instalación fallaba con Python 3.13+, que el iniciador prefería. | Se exige 3.12. |
| Media | Carrera entre borrar e importar el mismo contenido. | Reserva de hash en `LibraryGate`. |
| Media | Un archivo en uso convertía un borrado ya confirmado en un error 500. | Se informa en `files_left`. |
| Media | El borrado facial podía dejar recortes antiguos o páginas sin limpiar sin avisar. | Borrado de todos los recortes, `secure_delete` y comprobación del checkpoint. |
| Media | La descarga de GPU (varios GB) empezaba sin preguntar. | Pide consentimiento. |
| Baja | Nombres reservados de Windows al exportar; ZIP truncado si faltaba un original. | Corregidos. |
| Baja | Dependencias transitivas sin fijar; sin lint ni auditoría en CI. | Corregido. |

## Riesgos que permanecen

- Sin autenticación: el modo red solo es apto para redes de confianza.
- Sin métricas de precisión sobre fotos reales.
- Instalación no probada en un Windows recién instalado ni en GPU AMD o Intel.
- `GHSA-rr9w-vmjp-9cg9` (Pillow, `ImageMath`) sin versión corregida; el código afectado no se usa.
- CodeQL señala dos `py/path-injection` en la importación y el guardado en carpeta: elegir la ruta es la función, y solo se admite desde el propio equipo.

## Plan ejecutado

1. Integrar la PR #1 y Performance V2.
2. Corregir seguridad e integridad, con pruebas.
3. Probar CPU, CUDA, DirectML, E2E, instalación limpia y biblioteca sintética.
4. Actualizar documentación, CI y versión.
5. Publicar mediante pull request.
