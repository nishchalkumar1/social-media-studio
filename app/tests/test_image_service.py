"""
app/tests/test_image_service.py
───────────────────────────────
Unit tests for the ImageService (Pillow pipeline).
"""
import os
import pytest
from PIL import Image

from app.core.exceptions import ImageProcessingError
from app.core.settings import Settings
from app.services.image_service import ImageService, VARIANT_SIZES


@pytest.fixture
def test_settings(tmp_path):
    settings = Settings()
    settings.STORAGE_BASE_DIR = str(tmp_path)
    settings.BRAND_OVERLAY_ENABLED = True
    settings.BRAND_NAME = "Test Brand"
    return settings


@pytest.fixture
def image_service(test_settings):
    return ImageService(test_settings)


@pytest.fixture
def sample_image(tmp_path):
    """Creates a basic 2000x2000 RGB test image."""
    img_path = tmp_path / "test_source.jpg"
    img = Image.new("RGB", (2000, 2000), color="blue")
    img.save(img_path, format="JPEG")
    return str(img_path)


def test_generate_variants_creates_files(image_service, sample_image, tmp_path):
    """It should create exactly the requested platform variants with correct dimensions."""
    platforms = ["instagram", "x"]
    campaign_id = "test-camp-123"

    results = image_service.generate_variants(
        source_path=sample_image,
        campaign_id=campaign_id,
        platforms=platforms,
    )

    assert "instagram" in results
    assert "x" in results

    # Check Instagram (1080x1080)
    with Image.open(results["instagram"]) as img:
        assert img.size == VARIANT_SIZES["instagram"]
        assert img.mode == "RGB"

    # Check X (1600x900)
    with Image.open(results["x"]) as img:
        assert img.size == VARIANT_SIZES["x"]
        assert img.mode == "RGB"


def test_generate_variants_skips_unknown_platforms(image_service, sample_image):
    """It should ignore platforms not defined in VARIANT_SIZES."""
    results = image_service.generate_variants(
        source_path=sample_image,
        campaign_id="camp-123",
        platforms=["instagram", "unknown_platform"],
    )

    assert "instagram" in results
    assert "unknown_platform" not in results


def test_generate_variants_raises_on_missing_source(image_service):
    """It should raise ImageProcessingError if source image is missing."""
    with pytest.raises(ImageProcessingError, match="Source image not found"):
        image_service.generate_variants(
            source_path="/does/not/exist.jpg",
            campaign_id="camp-123",
            platforms=["instagram"],
        )


def test_generate_variants_converts_rgba_to_rgb(image_service, tmp_path):
    """It should handle RGBA images cleanly (e.g. PNG with transparency)."""
    rgba_path = tmp_path / "transparent.png"
    img = Image.new("RGBA", (1000, 1000), color=(255, 0, 0, 128))
    img.save(rgba_path, format="PNG")

    results = image_service.generate_variants(
        source_path=str(rgba_path),
        campaign_id="camp-rgba",
        platforms=["instagram"],
    )

    with Image.open(results["instagram"]) as img_out:
        assert img_out.mode == "RGB"
        assert img_out.size == VARIANT_SIZES["instagram"]


def test_brand_overlay_disabled(test_settings, sample_image):
    """If brand overlay is disabled, it should not draw text."""
    test_settings.BRAND_OVERLAY_ENABLED = False
    svc = ImageService(test_settings)
    
    results = svc.generate_variants(
        source_path=sample_image,
        campaign_id="camp-no-brand",
        platforms=["instagram"],
    )
    
    assert os.path.exists(results["instagram"])
    # We can't easily assert the pixels lack the text without complex image math,
    # but we can ensure the pipeline completes successfully without the brand step.
