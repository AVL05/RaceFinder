# Hoja de ruta

## Disponible en la 1.0

- Uso local en Windows, con importación de archivos o carpetas, análisis en segundo plano y recuperación tras reiniciar.
- Biblioteca con álbumes, rangos, favoritos, filtros y visor de originales.
- Búsqueda por dorsal exacto o parecido, revisión manual y análisis facial opcional con consentimiento y borrado.
- Exportación de originales, ZIP y catálogo CSV.
- Evaluación local con fotos etiquetadas y pruebas automatizadas de backend y navegador.
- Perfil de rendimiento opcional (Performance V2), CUDA y DirectML.

## Mejoras abiertas

| Objetivo | Qué ayudaría a cerrarlo |
| --- | --- |
| Medir precisión en carreras variadas | Evaluaciones locales con dorsales legibles e ilegibles, negativos y condiciones difíciles. Compartir resultados agregados con versión, tamaño de muestra y método. |
| Medir importación y análisis en bibliotecas grandes | Registrar volumen, CPU, GPU, tiempos y qué ocurre tras una pausa, un corte o al quedarse sin espacio. |
| Mejorar lecturas difíciles | Investigar ejemplos de dorsales lejanos, doblados o tapados y de números ajenos a un dorsal. Comparar propuestas en la partición de ajuste antes de tocar validación final. |
| Mejorar la experiencia de instalación | Probar en un Windows recién instalado y en otras GPU; valorar un empaquetado si simplifica el arranque y las actualizaciones. |
| Proteger el modo red | Acceso con código de emparejamiento antes de ampliar su uso. |

Estas son líneas de trabajo abiertas. Las propuestas pueden empezar como una incidencia con un caso reproducible, una comparación o un cambio acotado. [Guía de contribución](../CONTRIBUTING.md) · [Incidencias de RaceFinder](https://github.com/AVL05/RaceFinder/issues) · [Guía de evaluación](EVALUATION.md)
