"""Creates icon.ico for the exe from the same drawing as the tray icon."""
from odoo_printer_app import make_icon_image

img = make_icon_image("connected")
img.save("icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)])
print("icon.ico created")
