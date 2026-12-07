"""CLIP-based picture search for the bookstore."""

from functools import lru_cache

import numpy as np
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

from core.store import Store
from core.vector_index import VectorIndex

MODEL_ID = "openai/clip-vit-base-patch32"
INDEX_NAME = "clip_images"


@lru_cache(maxsize=1)
def load_model():
    """Load the pretrained CLIP model once."""
    device = "cpu"

    model = CLIPModel.from_pretrained(MODEL_ID)
    model = model.to(device)
    model.eval()

    processor = CLIPProcessor.from_pretrained(MODEL_ID)

    return model, processor, device


def encode_image(image):
    """Convert an image into a normalized vector."""
    model, processor, device = load_model()

    image = image.convert("RGB")

    inputs = processor(
        images=image,
        return_tensors="pt",
    )

    inputs = {key: value.to(device) for key, value in inputs.items()}

    with torch.inference_mode():
        features = model.get_image_features(**inputs)

        if not isinstance(features, torch.Tensor):
            features = features.pooler_output

        features = features / features.norm(dim=-1, keepdim=True).clamp_min(1e-12)

    return features.cpu().numpy()[0].astype(np.float32)


class PictureSearch:
    """Index catalogue images and find similar books."""

    def __init__(self, store=None):
        self.store = store or Store()

    def catalogue_images(self):
        """Collect all available catalogue images."""
        images = []

        for book in self.store.load("books"):
            paths = [
                book.cover_path,
                *book.figure_paths,
            ]

            for relative_path in paths:
                if not relative_path:
                    continue

                path = self.store.path(relative_path)

                if path.is_file():
                    images.append((book.book_id, path))

        return images

    def index_needs_update(self):
        """Check whether the saved index is outdated."""
        saved = self.store.load_vectors(INDEX_NAME)

        if saved is None:
            return True

        _, saved_ids = saved

        current_ids = [book_id for book_id, _ in self.catalogue_images()]

        return list(saved_ids) != current_ids

    def build_index(self):
        """Generate embeddings for catalogue images."""
        vectors = []
        ids = []

        for book_id, path in self.catalogue_images():
            with Image.open(path) as image:
                vector = encode_image(image)

            vectors.append(vector)
            ids.append(book_id)

            print(f"Indexed: {book_id}")

        matrix = np.stack(vectors) if vectors else np.empty((0, 512), dtype=np.float32)

        self.store.save_vectors(
            INDEX_NAME,
            matrix,
            ids,
        )

        return len(ids)

    def search(self, image, limit=10):
        """Return visually similar books."""
        if limit <= 0:
            return []

        if self.index_needs_update():
            self.build_index()

        index = VectorIndex.load(
            self.store,
            INDEX_NAME,
        )

        if index is None or len(index) == 0:
            return []

        query_vector = encode_image(image)

        matches = index.search(
            query_vector,
            k=len(index),
        )

        results = []
        seen = set()

        for book_id, score in matches:
            if book_id in seen:
                continue

            book = self.store.get_book(book_id)

            if book is not None:
                results.append((book, score))
                seen.add(book_id)

            if len(results) >= limit:
                break

        return results
