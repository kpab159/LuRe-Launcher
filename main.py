import flet as ft
from ui.app import LauncherApp


def main(page: ft.Page):
    LauncherApp(page)


if __name__ == "__main__":
    ft.run(main)