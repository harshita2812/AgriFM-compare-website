import unittest
import os

from ml.crop_recommendation import predict
from ml.train_crop_recommendation import load_dataset


class CropRecommendationTests(unittest.TestCase):
    def test_real_data_dataset_loads_all_expected_features(self):
        from pathlib import Path

        dataset = Path(os.environ.get("AGRIFM_DATA_ROOT", Path(__file__).resolve().parents[1] / "ml" / "data")) / "crop_dataset_rag_ready.json"
        if not dataset.exists():
            self.skipTest(
                "Real-data fixture unavailable: set AGRIFM_DATA_ROOT to a local directory "
                "containing crop_dataset_rag_ready.json; run "
                "$env:AGRIFM_DATA_ROOT='D:\\...'; .\\.venv\\Scripts\\python.exe -m unittest "
                "tests.test_crop_recommendation.CropRecommendationTests.test_real_data_dataset_loads_all_expected_features"
            )
        features, labels = load_dataset(dataset)
        self.assertEqual(len(features), 2200)
        self.assertEqual(len(labels), 2200)
        self.assertEqual(len(set(labels)), 22)
        self.assertTrue(all(len(row) == 7 for row in features))

    def test_trained_model_returns_prediction(self):
        result = predict({
            "nitrogen": 90,
            "phosphorus": 42,
            "potassium": 43,
            "temperature": 24,
            "humidity": 82,
            "ph": 6.5,
            "rainfall": 200,
        })
        self.assertTrue(result["available"])
        self.assertIn(result["recommended_crop"], result["model"]["type"] and [
            "apple", "banana", "blackgram", "chickpea", "coconut", "coffee",
            "cotton", "grapes", "jute", "kidneybeans", "lentil", "maize",
            "mango", "mothbeans", "mungbean", "muskmelon", "orange", "papaya",
            "pigeonpeas", "pomegranate", "rice", "watermelon",
        ])
        self.assertGreaterEqual(result["confidence"], 0)
        self.assertLessEqual(result["confidence"], 1)
        self.assertEqual(len(result["top_3"]), 3)
        self.assertTrue(all(0 <= item["probability"] <= 1 for item in result["top_3"]))
        self.assertEqual(result["model"]["cross_validation"]["method"], "5-fold stratified cross-validation")
        self.assertIn("majority_class", result["model"]["cross_validation"]["baselines"])
        self.assertIn("stratified_random", result["model"]["cross_validation"]["baselines"])
        self.assertIsNone(result["model"]["cross_validation"]["field_accuracy"])
        self.assertEqual(result["model"]["source_license_status"], "declared_unverified")


if __name__ == "__main__":
    unittest.main()
