# Temperatura máxima en La Libertad con PySpark

Proyecto académico de Cómputo Distribuido y Paralelo. Evalúa retrospectivamente la temperatura máxima del día siguiente en cinco celdas de La Libertad. La aplicación usa PySpark y Apache Spark MLlib.

## Dashboard y resultados

Descarga [Dashboard_Temperatura.html](entrega/Dashboard_Temperatura.html) desde GitHub y ábrelo en Chrome o Edge. Funciona sin conexión, con las predicciones de 2023–2024 incorporadas. Para ensayar la exportación, selecciona **Chepén**, **Últimos 30 días** y **Árbol CART**, y pulsa **Descargar Excel del filtro (.xlsx)**. [Ejemplo de Excel](entrega/Ejemplo_Excel_Chepen.xlsx).

Se consolidaron **18.265 registros** de NASA POWER de 2015 a 2024. El ajuste usó 2015–2021, la selección usó 2022 y la prueba reservó 2023–2024. La regresión lineal obtuvo **RMSE de 1,495 °C** y **MAE de 1,142 °C** en 3.655 predicciones de prueba. Persistencia obtuvo RMSE de 1,708 °C y conservó una ligera ventaja en el subconjunto de 808 casos cálidos. [Métricas](artifacts/modelo_cluster/resultados/summary.json) y [resultados por régimen](artifacts/modelo_cluster/resultados/errors_by_regime.json).

En Spark Standalone se registraron 201 tareas exitosas en 51 etapas, con dos ejecutores JVM en un equipo Windows. En Kaggle se usó Spark local con cuatro CPU lógicas. Los tiempos para hasta 12 millones de filas corresponden a una agregación de carga sintética. [Arquitectura](artifacts/figuras/arquitectura.png), [mediciones de Windows](artifacts/figuras/rendimiento.png) y [mediciones de Kaggle](artifacts/kaggle/rendimiento_kaggle.json).

## Demostración en Windows

Abre `entrega/Dashboard_Temperatura.html` en Chrome o Edge para usar el mapa sin conexión.
Para entrenar localmente, instala Python 3.10 o superior, Java 17 compatible y ejecuta:

```powershell
python -m pip install -r requirements-demo.txt
.\ejecutar_demo.cmd
```

Usa `.\ejecutar_demo.cmd --verificar` para validar las salidas sin arrancar Spark o
`.\ejecutar_demo.cmd --standalone` para el ensayo con dos workers en una máquina.
El [notebook de nube](notebooks/Temperatura_La_Libertad_Nube.ipynb) es importable en Kaggle y Google Colab.
[Abrir el notebook en Colab](https://colab.research.google.com/github/PSYCOLRF1/temperatura-la-libertad-spark/blob/main/notebooks/Temperatura_La_Libertad_Nube.ipynb).
Consulta [la validación técnica](docs/validacion_tecnica_usb.md) para ver procedencia, conteos y rúbrica.

## Reproducción

Se usaron Python 3.10 y Java 17 en Windows. Instala las dependencias en un entorno virtual. El verificador puede revisar las salidas incluidas usando solo Python. El comando de modelado requiere Spark y Java.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe scripts/obtener_datos.py --check
& .\.venv\Scripts\python.exe -m src.verificar_resultados --output artifacts/modelo_cluster/resultados
& .\.venv\Scripts\python.exe -m src.pronostico --master 'local[2]' --output .cache/modelo-reproducido
& .\.venv\Scripts\python.exe scripts/generar_dashboard.py --kaggle artifacts/kaggle
```

Para probar el modo Standalone en un equipo, utiliza el JDK y una ruta de salida nueva.

```powershell
& .\.venv\Scripts\python.exe scripts/ejecutar_cluster.py --evidence .cache/replica -- src/pronostico.py --output .cache/replica/resultados
```

El [notebook para importar a Kaggle](notebooks/Temperatura_La_Libertad_Kaggle.ipynb) genera el dashboard y las métricas al ejecutar todas las celdas en CPU. La configuración predeterminada reutiliza la medición de rendimiento de referencia. Cambia `REPETIR_BENCHMARK` a `True` para volver a medir el rendimiento.

## Procedencia y alcance

Los datos proceden del proyecto Prediction Of Worldwide Energy Resources (POWER) del NASA Langley Research Center, financiado por la NASA Earth Science Division. Se consultó **POWER Daily Point v2.10.5 el 28 de noviembre de 2026**. Los registros representan celdas de reanálisis y sustentan una evaluación retrospectiva. [Diccionario y procedencia](docs/diccionario_datos.md), [servicio Daily API](https://power.larc.nasa.gov/docs/services/api/temporal/daily/) y [guía de atribución del proveedor](https://power.larc.nasa.gov/docs/referencing/).
