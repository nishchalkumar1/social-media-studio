"""
app/services/image_service.py
──────────────────────────────
Image variant generation service using Pillow.

Pipeline per platform:
    1. Open source image (any format Pillow supports)
    2. Convert to RGB (handles RGBA, palette, greyscale inputs)
    3. Center-preserving crop → target platform size (ImageOps.fit)
    4. Optional brand overlay (text watermark by default)
    5. Save as JPEG to storage/variants/{campaign_id}/{platform}.jpg

Extensibility:
    - VARIANT_SIZES: Add new platforms here, zero code changes elsewhere
    - _apply_brand_overlay(): Replace text with PNG logo by overriding this
      single method — the public generate_variants() never needs to change

Output paths:
    storage/
    └── variants/
        └── {campaign_id}/
            ├── instagram.jpg   (1080 × 1080)
            └── x.jpg           (1600 × 900)
"""
import logging
import os
from typing import Final

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.core.exceptions import ImageProcessingError
from app.core.logging import campaign_id_var, platform_var
from app.core.settings import Settings

logger = logging.getLogger(__name__)

# ── Platform size registry ────────────────────────────────────────────────────
# Maps platform name → (width, height) in pixels.
# To add LinkedIn (1200×627): add one entry here.
VARIANT_SIZES: Final[dict[str, tuple[int, int]]] = {
    "instagram": (1080, 1080),
    "x":         (1600, 900),
}

# JPEG quality for saved variants (0-95; 90 balances quality and file size)
_JPEG_QUALITY: Final[int] = 90

# Watermark font size as fraction of image width
_FONT_SIZE_RATIO: Final[float] = 0.025

# Watermark padding as fraction of image width
_PADDING_RATIO: Final[float] = 0.015

# Watermark semi-transparent background alpha (0=transparent, 255=opaque)
_OVERLAY_ALPHA: Final[int] = 160


class ImageService:
    """Generates platform-specific image variants from a source image.

    Accepts Settings via constructor injection for testability.
    All methods are synchronous — Pillow is CPU-bound, not I/O-bound.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    # ── Public API ────────────────────────────────────────────────────────────

    def generate_variants(
        self,
        source_path: str,
        campaign_id: str,
        platforms: list[str],
    ) -> dict[str, str]:
        """Generate one image variant per platform and save to disk.

        Args:
            source_path:  Absolute path to the source image file.
            campaign_id:  Campaign UUID (used to build the output directory).
            platforms:    List of platform names to generate variants for.

        Returns:
            Dict mapping platform_name → saved_variant_path.
            Platforms without a defined size in VARIANT_SIZES are skipped.

        Raises:
            ImageProcessingError: If the source file cannot be opened or
                                   processed. Per-platform errors propagate.
        """
        campaign_id_var.set(campaign_id)
        logger.info(
            "Generating image variants: campaign_id=%s platforms=%s source=%s",
            campaign_id,
            platforms,
            source_path,
        )

        if not os.path.exists(source_path):
            raise ImageProcessingError(
                f"Source image not found: {source_path}"
            )

        variants: dict[str, str] = {}

        for platform in platforms:
            platform_var.set(platform)

            if platform not in VARIANT_SIZES:
                logger.warning(
                    "No size defined for platform=%s — skipping variant generation.",
                    platform,
                )
                continue

            size = VARIANT_SIZES[platform]
            dest_path = self._variant_path(campaign_id, platform)
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)

            try:
                self._process_image(source_path, dest_path, size)
                variants[platform] = dest_path
                logger.info(
                    "Variant saved: platform=%s size=%dx%d path=%s",
                    platform,
                    size[0],
                    size[1],
                    dest_path,
                )
            except ImageProcessingError:
                raise
            except Exception as exc:
                logger.exception(
                    "Unexpected error generating variant for platform=%s: %s",
                    platform,
                    exc,
                )
                raise ImageProcessingError(
                    f"Failed to generate variant for platform '{platform}': {exc}"
                ) from exc
            finally:
                platform_var.set("-")

        return variants

    def get_variant_path(self, campaign_id: str, platform: str) -> str:
        """Return the expected variant path (may not exist yet)."""
        return self._variant_path(campaign_id, platform)

    @staticmethod
    def supported_platforms() -> list[str]:
        """Return platforms that have a defined size."""
        return list(VARIANT_SIZES.keys())

    # ── Private: Image Processing ─────────────────────────────────────────────

    def _process_image(
        self,
        source_path: str,
        dest_path: str,
        size: tuple[int, int],
    ) -> None:
        """Open, crop, optionally watermark, and save a single variant.

        Args:
            source_path: Path to source image.
            dest_path:   Output JPEG path.
            size:        (width, height) target dimensions.
        """
        try:
            with Image.open(source_path) as img:
                # ── Normalise colour mode ─────────────────────────────────────
                # Convert palette/RGBA/greyscale → RGB so JPEG save always works
                if img.mode != "RGB":
                    img = img.convert("RGB")

                # ── Center-preserving crop ────────────────────────────────────
                # ImageOps.fit resizes AND crops to exact target size.
                # centering=(0.5, 0.5) keeps the subject in the centre.
                img = ImageOps.fit(
                    img,
                    size,
                    method=Image.LANCZOS,     # High-quality downscaling
                    centering=(0.5, 0.5),
                )

                # ── Brand overlay ─────────────────────────────────────────────
                if (
                    self._settings.BRAND_OVERLAY_ENABLED
                    and self._settings.BRAND_NAME.strip()
                ):
                    img = self._apply_brand_overlay(img, self._settings.BRAND_NAME)

                # ── Save ──────────────────────────────────────────────────────
                img.save(dest_path, format="JPEG", quality=_JPEG_QUALITY, optimize=True)

        except ImageProcessingError:
            raise
        except Exception as exc:
            raise ImageProcessingError(
                f"Image processing failed for size {size}: {exc}"
            ) from exc

    def _apply_brand_overlay(self, img: Image.Image, brand_name: str) -> Image.Image:
        """Apply a semi-transparent text watermark to the bottom-right corner.

        Design contract:
            - This method is the ONLY place that knows about the overlay style.
            - To replace with a PNG logo: override this method or inject a
              callable overlay strategy — generate_variants() never changes.

        Args:
            img:        RGB Pillow image.
            brand_name: Text to render as watermark.

        Returns:
            RGB Pillow image with watermark applied.
        """
        font = self._load_font(img.width)

        # Measure text bounding box using a temporary draw object
        dummy = ImageDraw.Draw(img.copy())
        bbox = dummy.textbbox((0, 0), brand_name, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]

        padding = max(8, int(img.width * _PADDING_RATIO))

        # Position: bottom-right corner
        x = img.width  - text_w - padding * 2
        y = img.height - text_h - padding * 2

        # ── Semi-transparent background pill ──────────────────────────────────
        # Work in RGBA to support transparency, then composite onto RGB base
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        overlay_draw.rounded_rectangle(
            [
                x - padding,
                y - padding,
                x + text_w + padding,
                y + text_h + padding,
            ],
            radius=max(4, padding // 2),
            fill=(0, 0, 0, _OVERLAY_ALPHA),
        )

        # Composite overlay onto image
        img_rgba = img.convert("RGBA")
        img_rgba = Image.alpha_composite(img_rgba, overlay)
        img = img_rgba.convert("RGB")

        # ── Draw brand text ───────────────────────────────────────────────────
        draw = ImageDraw.Draw(img)
        draw.text((x, y), brand_name, fill=(255, 255, 255), font=font)

        return img

    @staticmethod
    def _load_font(img_width: int) -> ImageFont.ImageFont:
        """Attempt to load a TrueType font; fall back to Pillow's built-in.

        Tries common system fonts in order. Falls back gracefully so the
        watermark always renders even without external font files.
        """
        font_size = max(14, int(img_width * _FONT_SIZE_RATIO))
        candidate_fonts = [
            "arial.ttf",
            "Arial.ttf",
            "DejaVuSans.ttf",
            "DejaVuSans-Bold.ttf",
            "LiberationSans-Regular.ttf",
        ]
        for font_name in candidate_fonts:
            try:
                return ImageFont.truetype(font_name, size=font_size)
            except OSError:
                continue

        logger.debug(
            "No TrueType font found — using Pillow default font for watermark."
        )
        # load_default() returns a small bitmap font; acceptable fallback
        return ImageFont.load_default()

    def _variant_path(self, campaign_id: str, platform: str) -> str:
        """Build the output path for a platform variant."""
        return os.path.join(
            self._settings.STORAGE_BASE_DIR,
            "variants",
            campaign_id,
            f"{platform}.jpg",
        )
