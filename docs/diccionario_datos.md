# Diccionario de datos y procedencia

La captura de las seis respuestas originales se realizó el 28 de noviembre de 2026 con NASA Langley Research Center POWER Daily Point v2.10.5, financiado por la Earth Science Division de la NASA. El servicio proporciona datos públicos sin cargo. NASA POWER solicita atribuir el proyecto y citar el servicio, su versión y la fecha de acceso. También solicita notificación en caso de publicación o redistribución. [Ficha de NASA POWER](https://power.larc.nasa.gov/resources/power-one-pager.pdf), [guía de atribución](https://power.larc.nasa.gov/docs/referencing/).

## Fuente y unidad de análisis

Cada fila contiene una fecha UTC y un punto solicitado del producto histórico **NASA POWER Daily Point**, comunidad Agricultura, del 1 de enero de 2015 al 31 de diciembre de 2024, ambos inclusive. Las respuestas identifican la API v2.10.5 y las fuentes MERRA2 y POWER. La unidad espacial es la celda del reanálisis asociada a la consulta. Los nombres de localidades identifican las coordenadas empleadas en la consulta y sirven de referencia geográfica. [API diaria de NASA POWER](https://power.larc.nasa.gov/docs/services/api/temporal/daily/) · [Fuentes meteorológicas](https://power.larc.nasa.gov/docs/methodology/data/sources_meteorology/)

El caso académico se vincula con el monitoreo de temperatura en La Libertad de la Dirección Zonal 3 del SENAMHI. Las series meteorológicas de este proyecto proceden de NASA. La validación con observaciones de estaciones queda como línea de trabajo antes de evaluar un uso operativo. El portal oficial de SENAMHI requiere registro para descargar los datos diarios de estaciones por su servicio institucional. [Servicios de la Dirección Zonal 3](https://www.gob.pe/institucion/senamhi/campa%C3%B1as/60085-servicios-de-la-direccion-zonal-3-senamhi-cajamarca) · [Descargas de estaciones del SENAMHI](https://www.gob.pe/9312-conocer-los-datos-hidrometeorologicos-del-peru-descargar-los-datos-meteorologicos)

## Cobertura

Las coordenadas de consulta son las de las capitales legales del cuadro 1.4 del compendio del INEI, convertidas a grados decimales con signo negativo para sur y oeste. La geometría devuelta emplea tres decimales, con orden longitud, latitud y elevación. La resolución nativa meteorológica documentada es de 0,5° de latitud por 0,625° de longitud. El manifiesto incluye centros aproximados obtenidos llevando las coordenadas al punto más cercano en esa cuadrícula, como referencia para interpretar cobertura. [Compendio Estadístico La Libertad 2025 del INEI](https://www.inei.gob.pe/media/MenuRecursivo/publicaciones_digitales/Est/CompDptal2025/LaLibertad2025.pdf) · [Resolución de NASA POWER](https://power.larc.nasa.gov/docs/tutorials/service-data-request/api/)

| ID | Localidad de consulta | Grupo geográfico de la localidad | Latitud | Longitud | Elevación devuelta (m) | Filas en CSV |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| `cascas` | Cascas | Interior | -7,479444 | -78,819722 | 1965,23 | 3653 |
| `chepen` | Chepén | Costa | -7,227500 | -79,429444 | 862,02 | 3653 |
| `huamachuco` | Huamachuco | Interior | -7,811111 | -78,046667 | 3378,92 | 3653 |
| `otuzco` | Otuzco | Interior | -7,902222 | -78,565556 | 1872,38 | 0 |
| `tayabamba` | Tayabamba | Interior | -8,275000 | -77,296111 | 3490,20 | 3653 |
| `trujillo` | Trujillo | Costa | -8,100000 | -79,030556 | 1872,38 | 3653 |

Las consultas de Otuzco y Trujillo devolvieron los mismos 18.265 valores diarios de las cinco variables, con la misma elevación de respuesta y el mismo centro aproximado de celda. Se conservan ambos JSON y se incluye solo la serie `trujillo` para evitar doble ponderación. El compendio ubica la capital de Trujillo a 74 m, mientras que la consulta NASA devuelve 1872,38 m. Esta diferencia y la extensión de la celda limitan la interpretación del resultado como temperatura de la localidad, especialmente para usos urbanos o de microclima. El prototipo estima el valor diario del producto NASA para las cinco celdas incluidas.

## Variables

CSV UTF-8 con coma como separador, punto decimal y fecha ISO 8601. La clave es `(site_id, date)`.

| Campo | Tipo | Unidad | Significado y validación |
| --- | --- | --- | --- |
| `site_id` | Cadena | Identificador | Punto de consulta del manifiesto. Obligatorio. |
| `date` | Fecha | Día UTC | Fecha del registro. Obligatoria y única por punto. |
| `latitude` | Decimal | Grados | Latitud de consulta, con signo negativo para sur. Obligatoria. |
| `longitude` | Decimal | Grados | Longitud de consulta, con signo negativo para oeste. Obligatoria. |
| `tmax` | Decimal | °C | Máxima del aire a 2 m, `T2M_MAX`. Rango admitido de −90 a 60 °C. El modelado deriva su objetivo con un desplazamiento de un día. |
| `tmin` | Decimal | °C | Mínima del aire a 2 m, `T2M_MIN`. Rango admitido de −90 a 60 °C. |
| `precip` | Decimal | mm/día | Precipitación corregida, `PRECTOTCORR`. Rango admitido ≥ 0. |
| `humidity` | Decimal | % | Humedad relativa a 2 m, `RH2M`. Rango admitido de 0 a 100. |
| `wind` | Decimal | m/s | Velocidad media diaria del viento a 2 m, `WS2M`. Rango admitido ≥ 0. |

Las validaciones admiten solo valores finitos y dejan vacío el campo ante un valor de relleno indicado por la API, un nulo o un valor fuera de rango. Si la mínima supera la máxima con ambos datos presentes, se marcan ambas temperaturas como inconsistentes. Se conserva el calendario y los conteos se publican en el manifiesto. El snapshot reproduce **18.265 filas**, cinco series de **3653 días**, 0 faltantes, 0 inválidos y 0 inconsistencias. El día UTC empieza a las 19:00 del día civil previo en Perú. El reanálisis permite evaluación retrospectiva. La disponibilidad en un sistema en tiempo real y la precisión frente a estaciones requieren una validación adicional.

## Reproducción y auditoría

- `data/raw/*.json` conserva los seis cuerpos de respuesta sin modificaciones.
- `data/manifest.json` incluye las URL, huellas, metadatos y banderas de calidad de cada fuente, además de la huella y la cobertura de la salida.
- `data/processed/weather_daily.csv` es la tabla normalizada de entrada al modelado. Su SHA-256 es `3e1bdfc3950101b52bc219fc5a44be7648e4d1c9f78ccaee96c5242248017ced`.

| Comando desde la raíz del proyecto | Resultado esperado |
| --- | --- |
| `python scripts/obtener_datos.py --download` | Adquiere únicamente los JSON ausentes mediante HTTPS público y genera la salida. |
| `python scripts/obtener_datos.py` | Regenera CSV y manifiesto a partir del snapshot local. |
| `python scripts/obtener_datos.py --check` | Reconstruye en memoria y comprueba identidad byte a byte del CSV y el manifiesto, incluidas las huellas de los seis JSON. |
| `python -m unittest discover -s data/tests -v` | Verifica calendario, unicidad, huellas y validación de anomalías controladas. |
