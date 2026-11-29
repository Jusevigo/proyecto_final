# Cambios de los PSets

## PSet 1

### Tres Propuestas

- Cambios en la primera propuesta. Problema a un enfoque de problema de negocio. Antes, estaba un problema como técnico.

- Predicción: Asentamiento de qué se predecirá y no dejar incertidumbre, como asegurar que solo se hará la predicción de una sola compañía.

- Datos: los que sí o sí se usaron.

- Acción: se borró la métrica y el umbral y solo se colocó la acción.

- Riesgos: Se plantearon riesgos ya sin la incertidumbre de la predicción.

- Cambios en la segunda propuesta. Acción sola sin métrica ni umbral.

- Cambios en la tercera propuesta. Problema estaba redactado con la solución, así que se cambió a un problema solamente.

- Acción se escribió sin métrica ni umbral.

### Comparar y seleccionar la idea más viable

- Aunque había una explicación debajo de la tabla, se ajustó valores y explicación dentro de la misma para que haya una explicación punto por punto.

### (P. de Proyecto) Problema de negocio y formulación de Ciencia de Datos.

- Predicción: Aunque se especificó que lo que se iba a hacer es una clasificación binaria, se aportó con más detalles cómo se obtiene la clasificación binaria del target.

- Unidad de Predicción: Se cambió a solo acción-fecha.

- Se cambió la métrica técnica y se explicó el costo de error.

- Baseline: se aumentó un baseline técnico y el baseline de negocio.

- Se modificó la acción para hablar específicamente de una acción concreta.

- Juicio cambiado a sistemático.

- Métrica de éxito modificada para tomar en cuenta capital. Todo esto se usó para redactar la parte 1 del documento técnico del proyecto final, ya se había usado el cambio de métrica previamente en el Pset3.

### (P. de proyecto) Viabilidad Técnica y Datos.

- Se aumentó el párrafo de universo, periodo y granularidad.

### (P. de Proyecto) Viabilidad de Negocio

- Se cambió un poco el objetivo quitando el hecho de la incertidumbre antes planteada.

### (P. de Proyecto) Riesgos

- Se quitó la investigación como posible solución, además de que el primer riesgo estaba mal haber escrito overfitting cuando lo que se quería era decir underfitting. Se cambió el enfoque del riesgo.

### Alcance del Semestre

- Se añadió ahora sí el producto final de cada etapa, se quitó la afirmación del backtesting y se puso lo que está fuera de alcance ahora sí sin ambigüedad.

### Pitch

- Aumento significativo de cifras, además de una diapositiva final con lo que se solicita.

## PSet 2

### Kestra

- Sugerencia: Añadir una sección de errors en el orquestador. Se generó la sección errors en aapl_ingestion.yml y además, para ver su funcionamiento se simuló el test_error_handling para generar errores sintéticos.

### Calidad de los Datos

- Ya que se sugiere más diagnóstico entonces se va a tratar de no usar las herramientas predefinidas por yfinance, ya que, por ejemplo, por default tiene la opción keepna = False. Para desglosar mejor los días faltantes se cambia esta disposición inicial en ingesta.py.

- Se retira también los dropna propios de la librería, y además las funciones de filtro para valores vacíos y duplicados.

- Se coloca la función diagnose_data_quality para que esta se encargue de medir completitud (cantidad y porcentajes de nulos), unicidad(duplicados), validez (precios no positivos o volúmenes negativos), consistencia (relaciones entre las características que proporciona yfinance como controlar que high no sea menor que algún valor o que low sea mayor que algún otro) y trazabilidad (balance de registros recibidos y descartados).

- Se coloca un seguro de deduplicación ahora en el main(). Al diagnosticar, no se encontró ningún problema.

- Para poder comparar contra el mercado bursátil se instala la librería pandas_market_calendars. Se genera la función diagnose_trading_calendar para poder comparar el periodo bursátil de la nueva librería basada en NASDAQ con la de yfinance. Con esto obtendremos un porcentaje de días que si están dentro de lo que debería ser el periodo bursátil como medida de completitud. Se obtuvo un 100%.

- Análisis de Splits: Apple realizó dos dividendos en el periodo que estamos analizando, en el 9 de junio de 2014 y el 31 de agosto del 2020. Se creó la función diagnose_stock_splits()que obtiene la data la fecha de los splits, analiza dos días bursátiles anteriores y psoteriores y se compara rendimientos de cierre y cierre ajustado para identificar variaciones mayores al 20% como una base para comenzar. Ninguno de los splits presentó un cambio del rendimiento mayor al 20%.

- Comparación con una fuente independiente: Se usó Alpha Vantage como datos de comparación de los usados. Alpha Vantage solo sirve con API Key y te da una por ser estudiante. Lo malo es que el periodo es limitado, por lo que solo se comparar en ese pedacito. Por otro lado, en el código se añadió en scripts el archivo validate_source_accuracy que permite precisamente comparar los datos de ambos orígenes. El script se encarga de hacer un resumen y de hacer varias comparaciones de métrica entre las features de ambas bases de datos. Los resultados se proporcionan en la carpeta quality en docs. Los datos muestran que no hay mucha diferencia entre los datos. Estas métricas se usaron en la sección Datos en el Proyecto Final.

### DBT

- Desde la construcción del PSet3 ya se incluyó los valores de apertura, clausura, clausura ajustada, etc..

- Se modificó el .sql de la fase Silver para que se puedan usar todas estas features.

- Se crearon múltiples tests en la capa silver y un test en la capa bronze. Para asegurar la continuidad se creó un test de silver respecto a bronze. Además, se creó un seed para poder efectuar un test de continuidad de sesiones bursátiles, para poder comparar siempre con la tabla de NASDAQ que usamos hace poco. También, se creó un assert incluso de calendario para asegurar la continuidad temporal en la que averiguamos en la solicitud de la data, si es que realmente está disponible.

- Al final, se creó otro test más para controlar que la entrada de los datos no tuviera errores al entrar y tenga una fecha fuera del periodo de estudio.

### Spark y OBT

- En build_obt.py se añadió una parte de código para no hacer solo Inner Join, sino para hacer Left Anti Join que es capaz de detectar registros huérfanos ya que devuelve únicamente los registros de la primera tabla o tabla izquierda que no tiene correspondencia con la tabla derecha. Se estableció esto en la sección datos del proyecto final.

## PSet 3

### EDA y features

- No sé a qué momento se borró una “r” en resumen_obt, pero ese era el problema y el error de relacion_obt solo parece ser porque no se ejecutó una celda antes.

- Me dice que falta ablación, pero investigué y es ver cómo afecta las features ya en una corrida. Por lo que no sería en esta sección. Lo que se hizo fue tomar RandomForest que fue el mejor modelo en validación y se le quitó las features de volatilidad para hacer un run que se guardó en MLFlow como random_forest_con_y_sin_volatilidad_historica. Run ID: f174d42bde9247cdbb18c14be83d11e4.

### Predicción y Validación

- Se añadió un markdown debajo de la celda donde se define el TimeSeriesSplit explicando la relación del horizonte con la venta de cinco días hábiles en el futuro, que es clave para que no haya data leakage.

### Línea base y candidatos

- Se añadió un modelo de estado del arte del modelo de redes neuronales TimesFM. Run ID: f29c26f203de41c8a81cb03b01b4cef8.

- Se añadió tres análisis con el prompt de ClaudeAI. Al principio la métrica que obtuvo fue muy buena, pero luego ya decayó al nivel del baseline.

### Hiperparámetros

- C no está entre 0.001 y 0.01, está entre 0.001 y 100. Es 1e2 no 1e-2. Hubo solo un pequeño error de tipeo en una tabla, pero en todo lo demás se aseguró que C estaba bien.

### MLFlow

- Al final de 06_verificacion_champion.ipynb se usa los alias de champion y challenger para reproducir el modelo. Además, ya había una verificación antes en el mismo ipynb donde se volvió a generar el ROC-AUC

### Selección y Negocio

- Se cambió la noción del champion, pero también se tuvo que añadir nuevos modelos. Random Forest pasó a ser champion.

- Se verificó con varios umbrales a ver si de alguna forma se podía ganar al Buy and Hold, pero finalmente este método fue el que mayores ganancias tuvo. Al elevar mucho el umbral se tenía el riesgo de no tener alertas, pero igual de esta forma solo se pudo igual al Buy and Hold, no superarlo.

### Reproducibilidad

- Los notebooks se estaban volviendo muy caóticos ya que no se podía topar los Runs del experiment y había que ser cuidadoso con qué se corría o no. Así que se hizo un cambio completo desde el notebook 03 al 06. En especial en el notebook 03 se definieron tres variables principales como booleanos que dependiendo su valor, hay una celda que hace o no algo respecto a MLFlows, o en el caso de TimesFM, para recalcular y obtener un nuevo modelo. Todo esto está en el nuevo Pset3 memo.

https://pointy-whistle-142.notion.site/Acceso-a-los-Endpoints-de-LLMs-365057374357804eb13fd6327f3c6b6a#0aa28c0df9cd4391a239a07a48fd04e4
