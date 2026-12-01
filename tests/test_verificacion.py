import unittest

from src.verificar_resultados import eval_tree, spark_window_mean


class PortableRegression(unittest.TestCase):
    def test_threshold_matches_chronological_double_accumulation(self):
        # Trujillo, 16–22 de marzo de 2023. El umbral real del árbol está
        # a un incremento de punto flotante de la media calculada en Spark.
        values = [22.11, 22.37, 24.04, 23.88, 22.68, 24.55, 24.77]
        mean = spark_window_mean(values)
        tree = {"feature": "tmax_mean7", "threshold": 23.485714285714288,
                "left": {"value": 24.111818181818183}, "right": {"value": 24.81470731707317}}
        self.assertEqual(eval_tree(tree, {"tmax_mean7": mean}), 24.81470731707317)
