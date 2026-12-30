# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Versiones según [SemVer](https://semver.org/lang/es/).

## [1.0.0]

### Añadido
- Perfil de rendimiento opcional `RACEFINDER_PERFORMANCE_V2=1`.
- `RaceFinder.cmd` para arrancar en Windows.
- `/api/health` informa de la versión; `SECURITY.md`, lint, auditoría de dependencias y Dependabot.
- `backend/tools/library_bench.py`: benchmark reproducible con biblioteca sintética.

### Seguridad
- **`--network` permitía a cualquier equipo de la red descargar archivos del repositorio, incluida la biblioteca.** Ahora sirve la interfaz compilada. Si usaste `pnpm run dev --network` en una red no fiable, considera expuestos esos datos.
- Elegir, importar y guardar en carpetas del anfitrión solo se permite desde el propio equipo.
- Cabeceras contra incrustación desde otras webs; `secure_delete` en SQLite.

### Corregido
- Borrar una foto mientras se importaba el mismo contenido podía dejar un registro sin archivo.
- DirectML se quedaba colgado con varios trabajadores.
- El borrado facial elimina también recortes antiguos e informa si no puede completar la limpieza.
- Los archivos en uso ya no interrumpen un borrado: se informa de ellos.
- Exportar nombres como `CON.jpg` o `a:b.jpg`; un ZIP con originales ausentes se rechaza en vez de llegar truncado.
- La instalación fallaba con Python 3.13 o posterior.

### Cambiado
- La descarga del soporte de GPU pide confirmación.
- Versiones de las dependencias de RapidOCR fijadas.

## [0.2.0]

Primera versión pública: importación, OCR de dorsales, álbumes, búsqueda por cara opcional, revisión, exportación y evaluación.
