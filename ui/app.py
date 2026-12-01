import flet as ft
from core.manager import GameManager
from core.game import Game
from .images import image_src
from .components import GameCard
from .dialogs import GameDialog


class LauncherApp:
    def __init__(self, page: ft.Page):
        self.page = page
        self.manager = GameManager()

        self.page.title = "🎮 LuRe Launcher"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.padding = 0
        self.page.window.width = 1000
        self.page.window.height = 700

        self.tf_search = ft.TextField(
            hint_text="Поиск по названию или жанру...",
            prefix_icon=ft.Icons.SEARCH,
            on_change=self._on_search,
            expand=True,
            border_radius=20,
        )

        self.grid = ft.GridView(expand=True, runs_count=4, max_extent=220,
                                spacing=15, run_spacing=15, padding=5)

        self.snack = ft.SnackBar(content=ft.Text(""))

        self._build_layout()
        wallpaper = self.manager.get_wallpaper()
        if wallpaper:
            self._set_wallpaper(wallpaper)
        self._refresh()

    def _build_layout(self):
        header = ft.Row(
            controls=[
                ft.Text("🎮 Мои игры", size=28, weight=ft.FontWeight.BOLD),
                ft.Container(expand=True),
                ft.IconButton(
                    icon=ft.Icons.SETTINGS,
                    icon_color=ft.Colors.WHITE_54,
                    tooltip="Настройки",
                    on_click=self._open_settings
                ),

                ft.FilledButton("+ Добавить игру",
                                icon=ft.Icons.ADD,
                                on_click=self._open_add_dialog),
            ],
        )
        search_row = ft.Row(controls=[self.tf_search])

        # Слой с обоями: лежит под контентом и растягивается на весь Stack.
        self.bg_image = ft.Image("", fit=ft.BoxFit.COVER, visible=False,
                                 error_content=ft.Container(visible=False))

        content = ft.Container(
            expand=True,
            padding=ft.Padding.all(20),
            content=ft.Column(
                expand=True,
                controls=[
                    header,
                    search_row,
                    ft.Container(content=self.grid, expand=True),
                    self.snack,
                ],
            ),
        )

        # fit=EXPAND заставляет обои занять всё окно целиком.
        self.page.add(
            ft.Stack(
                controls=[self.bg_image, content],
                fit=ft.StackFit.EXPAND,
                expand=True,
            )
        )

    # ---------- Рендер ----------
    def _refresh(self, query: str = ""):
        games = self.manager.search(query)
        self.grid.controls.clear()
        if not games:
            self.grid.controls.append(
                ft.Container(
                    alignment=ft.Alignment.CENTER,
                    content=ft.Text("Нет игр. Добавь первую! 🎯",
                                    size=16, color=ft.Colors.WHITE_54),
                )
            )
        else:
            for g in games:
                self.grid.controls.append(
                    GameCard(g, self._launch, self._edit, self._delete)
                )
        self.page.update()

    def _on_search(self, e):
        self._refresh(self.tf_search.value)

    # ---------- Действия ----------
    def _launch(self, game_id: str):
        ok, msg = self.manager.launch_game(game_id)
        self._show_snack(msg, ok)

    def _edit(self, game_id: str):
        game = self.manager.get_game(game_id)
        if game:
            self.page.show_dialog(GameDialog(self._save_game, game))

    def _delete(self, game_id: str):
        game = self.manager.get_game(game_id)
        if not game:
            return

        game_name = game.name  # сохраняем имя до удаления

        def confirm(e):
            self.manager.remove_game(game_id)
            dialog.open = False
            self.page.update()
            self._refresh(self.tf_search.value)
            self._show_snack(f"Удалено: {game_name}", True)

        def cancel(e):
            dialog.open = False
            self.page.update()

        dialog = ft.AlertDialog(
            title=ft.Text("Удалить игру?"),
            content=ft.Text(f"«{game_name}» будет удалена из списка."),
            actions=[
                ft.TextButton("Отмена", on_click=cancel),
                ft.FilledButton("Удалить", on_click=confirm,
                                style=ft.ButtonStyle(bgcolor=ft.Colors.RED_400)),
            ],
        )
        self.page.show_dialog(dialog)

    def _open_add_dialog(self):
        self.page.show_dialog(GameDialog(self._save_game))

    def _save_game(self, data: dict, game_id: str | None):
        if game_id:
            self.manager.update_game(game_id, **data)
            msg = "Игра обновлена"
        else:
            self.manager.add_game(Game(**data))
            msg = "Игра добавлена"
        self._refresh(self.tf_search.value)
        self._show_snack(msg, True)

    def _show_snack(self, text: str, success: bool = True):
        self.snack.content = ft.Text(text)
        self.snack.bgcolor = ft.Colors.GREEN_700 if success else ft.Colors.RED_700
        self.snack.open = True
        self.page.update()

    def _open_settings(self): 
        from .dialogs import SettingsDialog
        self.page.show_dialog(SettingsDialog(self.manager, self._apply_wallpaper))

    def _apply_wallpaper(self, path: str):
        self.manager.set_wallpaper(path)
        self._set_wallpaper(path)
        self.page.update()

    def _set_wallpaper(self, path: str) -> bool:
        src = image_src(path)
        if not src:
            self.bg_image.visible = False
            return False
        self.bg_image.src = src
        self.bg_image.visible = True
        return True