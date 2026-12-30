# RaceFinder Performance V2

> Las mediciones sobre originales reales son **históricas** (realizadas antes de publicar la 1.0.0) y no se han repetido para la release, que no usa fotos personales. En la 1.0.0 se ha comprobado con material sintético que el perfil funciona en CPU, CUDA y DirectML. [Validación](VALIDATION_REPORT.md)

## Comprobación en la 1.0.0 (material sintético)

100 fotos sintéticas de 3000×2000, RTX 3050 Laptop, una pasada por configuración con `library_bench.py`. No sustituye a la medición sobre originales ni es comparable con ella.

| Configuración | Trabajadores | Fotos/s | RAM máxima (MiB) | VRAM máxima del dispositivo (MiB) |
| --- | ---: | ---: | ---: | ---: |
| Predeterminada | 5 | 3,539 | 1.999 | 3.816 |
| Performance V2 | 3 | 3,399 | 1.496 | 1.630 |

En este material el perfil **no mejora el caudal**; reduce el consumo de memoria. Las métricas de OCR sobre 30 imágenes sintéticas fueron idénticas en CPU, CUDA y CUDA con V2.

## Referencia y comparación CUDA

La rama parte de `b2b1fa5`, que incluye la corrección del catálogo y fue la base de Native Engine. Su rama experimental conserva los nueve commits. La referencia histórica de 5.000 fotos en el portátil fue de 2,568 fotos/s, p95 de 1,87 s, 2.307 MiB de RSS máxima y 1.574 MiB de VRAM máxima del dispositivo. Los objetivos de rendimiento sostenido equivalen a 3,210, 3,851 y 5,135 fotos/s.

En la criba inicial de 24 originales, V2 conservó las 24 salidas exactas. El redimensionado rápido conservó el conjunto de dorsales en 22 fotos y la salida completa en 10. El lote de reconocimiento de 12 conservó números, textos y cajas en las 24, con coincidencia completa en 14. Ambos cambios permanecen en la suite de laboratorio.

El portátil i7-12650H con RTX 3050 Laptop completó tres repeticiones rotadas sobre los mismos 64 originales. Las cifras de rendimiento, latencia y picos de RSS son medianas de las tres pasadas. Las cuatro configuraciones conservaron las 64 salidas exactas en cada repetición.

| Configuración | Trabajadores observados | Fotos/s | p95 (s) | RSS máxima (MiB) |
|---|---:|---:|---:|---:|
| Referencia Python CUDA | 3 | 2,575 | 1,779 | 2.095 |
| V2, ruta exacta | 3 | 2,674 | 1,623 | 1.841 |
| V2, admisión adaptativa | 1–2 | 1,759 | 1,675 | 1.656 |
| V2, I/O Binding con entrada y salida en CPU | 3 | 2,441 | 1,876 | 1.847 |

Con tres trabajadores, V2 registró un 3,8 % más de fotos/s y un 12,1 % menos de RSS máxima. La VRAM del dispositivo varió con la carga del equipo. Los picos muestreados de la referencia abarcaron 912–1.945 MiB y los de V2 912–1.820 MiB. La política adaptativa redujo la admisión cuando bajó la RAM disponible y sacrificó caudal en ese escenario.

En la primera repetición de referencia, el lado largo se redimensionó en 44 de las 64 fotos. Los tiempos medios por llamada fueron 183 ms para descodificación y EXIF, 422 ms para redimensionado y 110 ms para la sesión del detector. El reconocedor hizo 208 llamadas, con una media de 62 ms. El solapamiento impide sumar esas medias para calcular el tiempo total. Se observaron seis formas de entrada del detector y el reconocedor ya llenó el lote de seis en 150 de 208 llamadas.

En un diagnóstico de 32 JPEG reales, la preparación RGB y EXIF pasó de 104,5 a 65,4 ms de media al evitar las copias. Los píxeles coincidieron en las 32 fotos. El orden de las dos variantes se alternó por foto.

En dos repeticiones de 48 fotos, la tabla de normalización conservó las 48 salidas exactas. El detector genera la tabla con la aritmética original y aplica los mismos valores `float32` a los píxeles `uint8`. La prueba de tensores comprueba la igualdad bit a bit. La mediana de la criba fue de 1,514 fotos/s para la referencia, 2,451 para la tabla con el paralelismo habitual de OpenCV y 2,823 para la tabla con un hilo OpenCV. Las pasadas de una misma configuración variaron mucho. [Documentación de OpenCV](https://docs.opencv.org/4.4.0/d2/de8/group__core__array.html)

### Pasadas de 220 originales

Se usaron tres trabajadores, dos hilos intra-op y 12 fotos de calentamiento. Cada configuración realizó dos pasadas con orden rotado. La referencia y V2 con tabla conservaron modelos y corpus idénticos. Las tres configuraciones conservaron las 220 salidas exactas en las dos pasadas.

| Configuración | Fotos/s por pasada | Mediana de fotos/s | p95 / p99 medianos (s) | RSS máxima mediana (MiB) | VRAM máxima mediana del dispositivo (MiB) |
|---|---:|---:|---:|---:|---:|
| Referencia Python CUDA | 1,727 / 2,040 | 1,884 | 3,589 / 5,491 | 2.140 | 1.908 |
| V2 con tabla de normalización | 2,276 / 2,987 | 2,632 | 2,294 / 3,328 | 1.783 | 1.889 |
| V2 con tabla y un hilo OpenCV | 2,224 / 2,931 | 2,577 | 2,479 / 3,675 | 1.766 | 1.875 |

Frente a la referencia de esta matriz, V2 con tabla registró un 39,7 % más de fotos/s, un 16,7 % menos de RSS máxima mediana y un 36,1 % menos de p95 mediano. Las condiciones del equipo variaron entre pasadas. Por ejemplo, la segunda pasada de V2 con tabla arrancó con 5.464 MiB de RAM disponible y 195 MiB de VRAM ya ocupada, frente a 3.728 y 1.062 MiB para la segunda referencia. También cambió el límite de arena permitido. La mediana de V2 supera en un 2,5 % el caudal de la tanda histórica de 5.000. Esa diferencia entre tamaños sirve como contexto. Alcanzar el mínimo de 3,210 fotos/s sigue pendiente de una repetición controlada de larga duración con el mismo corpus y presupuesto.

## Proveedores y etapas auxiliares

- **Lote de detector entre fotos.** Un lote de dos tensores de la misma forma agotó la arena CUDA de 612 MiB en el diagnóstico. ONNX Runtime rechazó una reserva adicional de 150 MiB en un nodo `Mul`. Se mantiene una entrada por llamada al detector con el presupuesto actual.
- **TensorRT.** ONNX Runtime 1.32.0 enumeró el proveedor, pero la sesión real terminó en CPU porque faltaba `nvinfer_10.dll`. Quedaron bloqueadas las mediciones de TensorRT, incluidas sus variantes de precisión. FP16 requiere evaluación de las salidas y la precisión frente a FP32. INT8 necesita además un conjunto de calibración separado de la validación. [Requisitos y opciones de TensorRT](https://onnxruntime.ai/docs/execution-providers/TensorRT-ExecutionProvider.html)
- **Miniaturas y vistas previas.** Las dos repeticiones de 48 originales generaron JPEG idénticos byte a byte. En miniaturas la variante tardó 224 y 103 ms frente a 134 y 99 ms. En vistas previas tardó 425 y 353 ms frente a 419 y 377 ms. Se conserva la generación actual con decodificación JPEG reducida y Lanczos. La variante queda disponible en la suite.
- **SQLite y Rust selectivo.** Las operaciones SQLite de la fase anterior duraron aproximadamente 0,29–11,92 ms frente a cientos de milisegundos en las etapas principales de imagen. Los perfiles de esta fase señalan el redimensionado y la decodificación como los siguientes candidatos. Probar una biblioteca nativa adicional requiere comparar sus píxeles y el OCR de extremo a extremo con Pillow y OpenCV.

Los resultados de esta ejecución están en `data_bench/perf-v2-cuda64.json`, `data_bench/perf-v2-lut48.json`, `data_bench/perf-v2-cuda220.json`, `data_bench/perf-v2-provider-probe.json`, `data_bench/perf-v2-derivatives.json` y `data_bench/perf-v2-synth.json`. El directorio `data_bench` es local y está excluido de Git.

## Reproducir

Desde la raíz, usa el entorno habitual del backend. Instala `psutil` como dependencia de medición en un directorio aislado.

```powershell
uv pip install --target data_bench/performance-deps psutil==7.2.2
$env:PYTHONPATH = (Resolve-Path data_bench/performance-deps).Path
$python = '.\backend\.venv\Scripts\python.exe'
$photos = 'D:\Fotos\Carrera'

& $python backend/tools/performance_v2.py $photos --device cuda --profiles reference v2 adaptive io-binding --size 64 --workers 3 --threads 2 --warmup 10 --repeat 3 --out data_bench/performance-cuda64.json
& $python backend/tools/performance_v2.py $photos --device cuda --profiles reference lut lut-cv1 --size 48 --workers 3 --threads 2 --warmup 10 --repeat 2 --out data_bench/performance-lut48.json
& $python backend/tools/performance_v2.py $photos --device cuda --profiles reference lut lut-cv1 --size 220 --workers 3 --threads 2 --warmup 12 --repeat 2 --out data_bench/performance-cuda220.json
& $python backend/tools/performance_onnx_probe.py $photos --out data_bench/performance-providers.json
& $python backend/tools/performance_derivatives.py $photos --size 48 --repeat 2 --out data_bench/performance-derivatives.json
```

`reference` reproduce la configuración Python de la fase anterior con tres trabajadores y dos hilos intra-op al usar estos comandos. `v2` aísla los cambios de copia y detección. `lut` añade la tabla de normalización que usa el perfil de aplicación. `adaptive` deja la concurrencia a la política de recursos. `legacy` permite medir la configuración que usa el backend con la opción V2 desactivada. `fast-resize`, `batch12`, `io-binding` y `lut-cv1` permiten aislar hipótesis en procesos independientes.

Para el sobremesa con RTX 5060 Ti, usa los mismos comandos, originales, perfiles y tamaños. Conserva el hash del listado y de los modelos en el JSON. Ejecuta las tandas de una en una y registra el modo de energía y la carga de CPU, RAM y GPU. La suite rota el orden de las variantes entre repeticiones y calienta las sesiones antes de medir. Los tiempos se refieren a OCR sobre originales. Las miniaturas y las vistas previas se miden por separado. La RAM corresponde al proceso y la VRAM al dispositivo NVIDIA completo.

Añade `--arena-mib` con un valor de 128 a 768 para igualar el límite CUDA por modelo entre pasadas de los perfiles ajustados. La suite comprueba que la VRAM libre permite aplicar ese límite antes de cargar los modelos.

Para validar el caudal sostenido, ejecuta esta matriz de 5.000 originales en cada equipo con carga externa estable. Comprueba en el JSON que coinciden el corpus, los modelos, los proveedores activos y el presupuesto de VRAM. Registra el tiempo, los picos de memoria y la equivalencia por repetición.

```powershell
& $python backend/tools/performance_v2.py $photos --device cuda --profiles reference lut --size 5000 --workers 3 --threads 2 --arena-mib 768 --warmup 12 --repeat 2 --out data_bench/performance-cuda5000.json
```

## Precisión absoluta

El portátil dispone de originales reales y el catálogo de evaluación contiene cero etiquetas. Para construir una muestra, ejecuta `backend/tools/eval_folder.py plantilla` sobre una carpeta autorizada y marca los dorsales que una persona puede leer. Conserva solamente las fotos revisadas en el JSON. Las listas vacías representan negativos revisados. Incluye dorsales pequeños, parcialmente tapados, inclinados, varios corredores y fondos con texto. Separa calibración, ajuste y evaluación final. Mantén juntos los originales repetidos.

Como comprobación del procedimiento, ambas configuraciones devolvieron las mismas salidas en diez fotos sintéticas etiquetadas. Se obtuvieron 10 verdaderos positivos, 2 falsos positivos y 0 falsos negativos en ambas. La precisión fue del 83,3 %, la exhaustividad del 100 % y el F1 del 90,9 % en esa muestra sintética.

```powershell
& $python backend/tools/performance_v2.py $photos --device cuda --profiles reference lut --size 100 --warmup 8 --repeat 3 --labels "$photos\racefinder-etiquetas.json" --split test --out data_bench/performance-precision.json
```

Selecciona un tamaño que quepa en la partición etiquetada. El informe calcula precisión, exhaustividad y F1 por foto y dorsal mediante el evaluador existente. Para medir precisión geométrica hacen falta cajas anotadas. La igualdad de salidas del OCR sirve como regresión entre configuraciones. [Guía del evaluador](EVALUATION.md)

## Configuración y rollback

El perfil se activa con `RACEFINDER_PERFORMANCE_V2=1`. Requiere reinicio del backend para que se aplique a las sesiones. Para volver a la configuración original, elimina la variable y reinicia. [ADR de integración y rollback](PERFORMANCE-V2-ADR.md)

## Decisión por optimización

| Optimización | Decisión | Evidencia y condición |
|---|---|---|
| Sesiones ORT ajustadas, admisión CUDA y recuperación por modelo | CONDITIONAL GO | Perfil optativo. La admisión evita inferencias simultáneas sobre una misma arena. Las pruebas ejercitan la recuperación tras OOM y el rechazo de entradas inválidas. |
| Menos copias, omisión de recortes descartados y tabla del detector | CONDITIONAL GO | Salidas exactas en las dos pasadas de 220 y menor pico de RAM observado. Validar precisión etiquetada y un lote de 5.000 antes de cambiar el valor predeterminado. |
| Admisión adaptativa por RAM y VRAM | CONDITIONAL GO | Perfil optativo. En condiciones de poca RAM reduce los trabajadores y prioriza estabilidad. |
| Lote de detector entre fotos y lote de reconocimiento de 12 | NO-GO | Fallo de arena CUDA con dos entradas del detector. El lote de reconocimiento de 12 modificó confianzas y necesita evaluación etiquetada. |
| I/O Binding con entradas y salidas en CPU | NO-GO | Salidas exactas y caudal mediano inferior a V2 en las tres repeticiones de 64. |
| Un hilo global de OpenCV | NO-GO para promover | La ventaja de la criba de 48 se invirtió en la comparación de 220. El ajuste también afectaría a otras operaciones del proceso. |
| Redimensionado rápido | NO-GO para promover | Cambió el conjunto de dorsales de dos originales en la criba de 24. |
| Miniaturas y vistas previas | NO-GO | Igualdad byte a byte, con tiempos variables y sin ahorro consistente. |
| TensorRT, FP16, INT8 y modelos alternativos | NO-GO en esta fase | Falta una dependencia del proveedor TensorRT y hacen falta fotos etiquetadas para validar precisión. INT8 necesita además calibración independiente. |
| SQLite y portabilidad selectiva mediante Rust | NO-GO en esta fase | Se conserva SQLite. Una ruta Rust de imagen requiere una mejora frente a Pillow/OpenCV con equivalencia comprobada. |


## Verificación

Resultados de la versión publicada en el [informe de validación](VALIDATION_REPORT.md). Para una comparación rápida sin fotos personales, `backend/tools/library_bench.py` mide importación, análisis, búsqueda, memoria y recuperación con una biblioteca sintética (añade `--v2` para el perfil).
