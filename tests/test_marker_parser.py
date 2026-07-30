import base64
import hashlib

from textbook_pipeline.parsers.marker import MarkerEngine, _parse_marker_html


def test_parse_marker_html_extracts_text_and_math() -> None:
    text, expressions = _parse_marker_html(
        '<p block-type="Equation">Solve <math display="block">'
        r"\frac{x + 1}{2} = 4"
        "</math>.</p>"
    )

    assert text == r"Solve \frac{x + 1}{2} = 4 ."
    assert expressions == [r"\frac{x + 1}{2} = 4"]


def test_walk_blocks_preserves_equation_latex() -> None:
    output = []
    MarkerEngine()._walk_blocks(
        [
            {
                "id": "/page/0/Equation/1",
                "block_type": "Equation",
                "polygon": [[10, 20], [110, 20], [110, 60], [10, 60]],
                "html": '<p><math display="block">2x + 5 = 17</math></p>',
                "children": [],
            }
        ],
        page_index=0,
        output=output,
    )

    assert len(output) == 1
    assert output[0].text == "2x + 5 = 17"
    assert output[0].latex == "2x + 5 = 17"
    assert output[0].bbox is not None
    assert output[0].bbox.model_dump() == {
        "left": 10.0,
        "top": 20.0,
        "right": 110.0,
        "bottom": 60.0,
    }


def test_walk_blocks_extracts_and_scrubs_image_payload() -> None:
    image = b"\x89PNG\r\n\x1a\nsynthetic-test-image"
    encoded = base64.b64encode(image).decode()
    nodes = [
        {
            "id": "/page/0/Figure/1",
            "block_type": "Figure",
            "polygon": [[10, 20], [110, 20], [110, 60], [10, 60]],
            "html": "",
            "images": {"/page/0/Figure/1": encoded},
            "children": [],
        }
    ]
    output = []
    assets = []

    MarkerEngine()._walk_blocks(nodes, page_index=0, output=output, assets=assets)

    assert output[0].properties["image_keys"] == ["/page/0/Figure/1"]
    assert len(assets) == 1
    assert assets[0].data == image
    assert assets[0].media_type == "image/png"
    assert assets[0].sha256 == hashlib.sha256(image).hexdigest()
    assert nodes[0]["images"]["/page/0/Figure/1"] == {
        "externalized": True,
        "media_type": "image/png",
        "sha256": assets[0].sha256,
        "byte_size": len(image),
    }
