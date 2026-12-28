"""A computer whose screen is a drawing, for tests that need no display."""

from PIL import Image, ImageDraw


class FakeComputer:
    size, scale = (800, 600), 1.0
    opens_pages = False

    def __init__(self):
        self.done = []
        self.labels = {"Name": (100, 100), "Save": (100, 300)}
        self.on_perform = lambda name, args: None

    def screenshot(self):
        image = Image.new("RGB", self.size, "white")
        draw = ImageDraw.Draw(image)
        for text, (x, y) in self.labels.items():
            draw.rectangle((x, y, x + 120, y + 30), outline="black", width=2)
            draw.text((x + 20, y + 8), text, fill="black")
        for i, (name, args) in enumerate(self.done):
            if name == "type":
                draw.text((500, 20 + 14 * i), args["text"], fill="black")
        return image

    def zoom(self, region):
        return self.screenshot().crop(region)

    def perform(self, name, args):
        self.done.append((name, args))
        self.on_perform(name, args)

    def close(self):
        pass

    def middle(self, label):
        x, y = self.labels[label]
        return [x + 60, y + 15]
