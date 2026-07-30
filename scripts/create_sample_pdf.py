from pathlib import Path

import fitz


def create_balance_figure() -> bytes:
    figure = fitz.open()
    page = figure.new_page(width=456, height=220)
    page.draw_line((45, 160), (411, 160), color=(0.1, 0.1, 0.1), width=4)
    page.draw_line((228, 48), (228, 175), color=(0.1, 0.1, 0.1), width=4)
    page.draw_line((185, 190), (271, 190), color=(0.1, 0.1, 0.1), width=4)
    page.draw_line((90, 160), (90, 115), color=(0.2, 0.4, 0.8), width=2)
    page.draw_line((366, 160), (366, 115), color=(0.2, 0.4, 0.8), width=2)
    page.draw_rect(fitz.Rect(50, 85, 130, 115), color=(0.2, 0.4, 0.8), width=2)
    page.draw_rect(fitz.Rect(326, 85, 406, 115), color=(0.2, 0.4, 0.8), width=2)
    page.insert_text((72, 106), "3y - 4", fontsize=14)
    page.insert_text((354, 106), "11", fontsize=14)
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
    image = pixmap.tobytes("png")
    figure.close()
    return image


def create_sample_pdf(path: Path) -> None:
    document = fitz.open()
    first = document.new_page(width=612, height=792)
    first.insert_text((72, 80), "Linear Equations", fontsize=22)
    first.insert_text(
        (72, 125),
        "A linear equation relates variables using expressions of degree one.",
        fontsize=12,
    )
    first.insert_text((120, 180), "2x + 5 = 17", fontsize=18)
    first.insert_text((72, 225), "Subtract 5 from both sides, then divide by 2.", fontsize=12)
    first.insert_text((120, 270), "x = 6", fontsize=18)

    second = document.new_page(width=612, height=792)
    second.insert_text((72, 80), "Worked Example", fontsize=20)
    second.insert_text((72, 125), "Solve 3y - 4 = 11.", fontsize=12)
    second.insert_text((72, 165), "Add 4 to both sides: 3y = 15.", fontsize=12)
    second.insert_text((72, 205), "Divide by 3: y = 5.", fontsize=12)
    second.insert_image(fitz.Rect(72, 245, 528, 465), stream=create_balance_figure())
    second.insert_text((220, 490), "Figure 1: Balance model", fontsize=12)

    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(path)
    document.close()


if __name__ == "__main__":
    create_sample_pdf(Path("data/samples/linear-equations.pdf"))
