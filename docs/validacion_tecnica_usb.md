# Validación técnica para ejecutar y sustentar

## Rúbrica técnica

| Fuente | Requisito | Evidencia en el paquete |
| --- | --- | --- |
| Enunciado p. 1, §2.a–d | Identificar el proceso, buscar datos y delimitar el caso | Se usa como referencia el monitoreo de la DZ3 del SENAMHI. Las series del experimento son estimaciones históricas de NASA POWER en cinco celdas. `docs/diccionario_datos.md`, `data/manifest.json` y `data/raw/` documentan las consultas y los originales. |
| pp. 1–2, §2.e y §3.f | Analizar, seleccionar, tratar y aplicar el modelo | `src/pronostico.py`, `artifacts/modelo_cluster/resultados/eda_sites.csv` y el verificador reproducen la preparación y el cálculo de métricas. |
| p. 1, §2.f | Implementar una solución distribuida con ML | `scripts/ejecutar_cluster.py` y las trazas de `artifacts/modelo_cluster/` registran dos ejecutores JVM en una máquina. Kaggle usa Spark local. |
| pp. 2–3, §3.g y rúbrica del informe | Presentar resultados | `summary.json`, los CSV de predicciones, el dashboard y las tablas de rendimiento registran métricas, sumas de control y tiempos de cada entorno. |
| p. 2, §5 | Incorporar los temas del curso | La evidencia cubre particiones, tareas, intercambio de datos, memoria, rendimiento paralelo y recuperación de una tarea. El alcance se describe en `docs/arquitectura.md`. |

## Procedencia y conteos

El manifiesto declara las URL, la versión 2.10.5 de POWER Daily Point, la fecha de consulta, las coordenadas y los SHA-256. El diccionario enumera las variables y sus unidades. `python scripts/obtener_datos.py --check` reconstruye el CSV a partir de las seis respuestas locales y comprueba el hash publicado. Otuzco se excluye por duplicar la serie de Trujillo.

Hay 18.265 registros diarios de entrada entre 2015 y 2024. Las ventanas temporales producen 18.230 filas supervisadas. Se reparten en 12.750 de entrenamiento, 1.825 de validación y 3.655 de prueba. La exportación del dashboard selecciona una celda y un periodo. Para Chepén hay 30 filas en el periodo corto y 731 en la prueba completa.

## Entornos

Los benchmarks guardados identifican Windows y Kaggle. La referencia de Kaggle registró cuatro CPU lógicas y `local[4]`. Standalone registró 201 tareas exitosas en 51 etapas, repartidas entre dos ejecutores en un único equipo Windows. Los resultados sintéticos miden tiempo de agregación. El tiempo de la ejecución del modelo se guarda aparte en `ejecucion.json`.

La demostración sin conexión funciona al abrir el HTML en el navegador. El entrenamiento requiere que Python 3.10 o superior, Java 17 compatible y las dependencias de `requirements-demo.txt` estén disponibles. El entrenamiento local de referencia usó Python 3.10 y Java 17.
