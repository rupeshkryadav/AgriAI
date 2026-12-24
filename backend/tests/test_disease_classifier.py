import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import ai_service
from app.disease_features import FEATURE_VERSION, image_features


def test_disease_feature_vector_is_stable_and_finite():
    image = Image.new("RGB", (47, 31), (90, 140, 60))
    vector = image_features(image)
    assert vector.shape == (224,)
    assert vector.dtype.name == "float32"
    assert np.isfinite(vector).all()
    assert FEATURE_VERSION == "rgb-grid-hist-hog-v1"


def test_local_random_forest_prediction_uses_saved_classifier_contract(monkeypatch):
    class SavedModelStub:
        classes_ = ["Tomato_healthy", "Tomato_Late_blight"]

        def predict_proba(self, features):
            assert features.shape == (1, 224)
            return [[0.2, 0.8]]

    monkeypatch.setattr(ai_service, "_load_disease_rf", lambda *_signature: SavedModelStub())
    image = Image.new("RGB", (24, 24), (50, 120, 50))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    result = ai_service._local_rf_prediction(stream.getvalue())
    assert result == {"disease": "Tomato_Late_blight", "confidence": None, "score": 80.0, "source": "local_random_forest"}
