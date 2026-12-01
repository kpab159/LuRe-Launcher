import flet as ft
from core.game import Game
from core.exe_icon import extract_exe_icon, is_auto_icon, looks_like_exe


class GameDialog(ft.AlertDialog):
    """Диалог добавления/редактирования игры."""

    def __init__(self, on_save, game: Game | None = None):
        super().__init__()
        self.on_save = on_save
        self.game = game
        self._cover_auto = False    # обложка сейчас — автоматическая иконка exe
        self._applying_auto = False  # защита от сброса флага при programmatic установке

        self.tf_name = ft.TextField(label="Название*", value=game.name if game else "")
        self.tf_path = ft.TextField(label="Путь к .exe*", value=game.path if game else "",
                                      on_blur=self._on_path_changed,
                                      on_change=self._on_path_changed)
        self.tf_cover = ft.TextField(label="Обложка (URL/путь)", value=game.cover if game else "",
                                      on_change=self._on_cover_typed)
        self.tf_genre = ft.Dropdown(
            label="Жанр",
            value=game.genre if game else "Другое",
            options=[ft.dropdown.Option(g) for g in
                     ["Action", "RPG", "Стратегия", "Инди", "Спорт", "Другое"]],
        )
        self.tf_desc = ft.TextField(label="Описание", multiline=True, min_lines=2,
                                    value=game.description if game else "")
        self.file_picker = ft.FilePicker(on_result=self._on_file_picked)

        self.title = ft.Text("Редактировать игру" if game else "Добавить игру")
        self.content = ft.Column(
            tight=True, width=400, scroll=ft.ScrollMode.AUTO,
            controls=[
                self.tf_name,
                ft.Row([
                    self.tf_path,
                    ft.IconButton(icon=ft.Icons.FOLDER_OPEN, action=ft.PickFiles(self.file_picker, allowed_extensions=["exe"]))
                ]),
                self.tf_cover,
                self.tf_genre,
                self.tf_desc
            ],
        )
        self.actions = [
            ft.TextButton("Отмена", on_click=lambda e: self.page.pop_dialog()),
            ft.FilledButton("Сохранить", on_click=self._save),
        ]

        # Если обложка уже установлена пользователем — флаг False
        # Если это наша авто-иконка — True, если пустая — будет заполнена при did_mount
        if game:
            self._cover_auto = is_auto_icon(game.cover)

    def did_mount(self):
            self.page.services.append(self.file_picker)
            self.page.update()
            # Обложки нет, а exe указан — подтягиваем иконку сразу при открытии
            if not (self.tf_cover.value or "").strip() and looks_like_exe(self.tf_path.value):
                self._apply_exe_icon(self.tf_path.value)
                self.update()

    def _on_file_picked(self, e: ft.FilePickerResultEvent):
        if e.files and len(e.files) > 0:
            self.tf_path.value = e.files[0].path
            self.tf_path.update()
            self._apply_exe_icon(e.files[0].path)

    def _on_cover_typed(self, e):
        # Пользователь ввёл обложку вручную — авто-иконка больше не приоритетна
        if not self._applying_auto:
            self._cover_auto = False

    def _on_path_changed(self, e=None):
        path = (self.tf_path.value or "").strip()
        if path.lower().endswith(".exe"):
            self._apply_exe_icon(path)

    def _apply_exe_icon(self, exe_path: str):
        """Автоматически ставит иконку .exe как обложку, если пользователь
        не указал свою."""
        cover = (self.tf_cover.value or "").strip()
        if cover and not self._cover_auto:
            return  # пользователь уже выбрал свою обложку — не трогаем
        icon = extract_exe_icon(exe_path)
        if icon:
            self._cover_auto = True
            self._applying_auto = True
            self.tf_cover.value = icon
            self._applying_auto = False
            try:
                self.tf_cover.update()
            except Exception:
                pass

    def _save(self, e):
        name = (self.tf_name.value or "").strip()
        path = (self.tf_path.value or "").strip()
        if not name or not path:
            self.tf_name.error_text = "" if name else "Обязательное поле"
            self.tf_path.error_text = "" if path else "Обязательное поле"
            self.update()
            return
        cover = (self.tf_cover.value or "").strip()
        if not cover and looks_like_exe(path):
            cover = extract_exe_icon(path)
        data = dict(name=name, path=path,
                    cover=cover,
                    genre=self.tf_genre.value,
                    description=self.tf_desc.value.strip())
        self.on_save(data, self.game.id if self.game else None)
        self._close()

    def _close(self):
        self.page.pop_dialog()

class SettingsDialog(ft.AlertDialog):
    def __init__(self, manager, on_save):
        super().__init__()
        self.manager = manager
        self.on_save = on_save
        
        self.file_picker = ft.FilePicker(on_result=self._on_file_picked)
        
        self.tf_wallpaper = ft.TextField(
            label="Путь к обоям", 
            value=self.manager.get_wallpaper(),
            read_only=True,
            expand=True
        )

        self.title = ft.Text("Настройки")
        self.content = ft.Column(
            tight=True, width=400,
            controls=[
                ft.Text("Выберите картинку для фона:"),
                ft.Row([
                    self.tf_wallpaper,
                    ft.IconButton(
                        icon=ft.Icons.IMAGE_SEARCH, 
                        action=ft.PickFiles(self.file_picker, allowed_extensions=["png", "jpg", "jpeg"])
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CLEAR,
                        icon_color=ft.Colors.RED_300,
                        tooltip="Убрать обои",
                        on_click=self._on_clear
                    )
                ])
            ]
        )
        self.actions = [
            ft.TextButton("Закрыть", on_click=lambda e: self.page.pop_dialog())
        ]

    def did_mount(self):
        self.page.services.append(self.file_picker)
        self.page.update()

    def _on_file_picked(self, e: ft.FilePickerResultEvent):
        if e.files and len(e.files) > 0:
            path = e.files[0].path
            self.tf_wallpaper.value = path
            self.tf_wallpaper.update()
            self.on_save(path) # Передаем путь в app.py

    def _on_clear(self, e):
        self.tf_wallpaper.value = ""
        self.tf_wallpaper.update()
        self.on_save("")  # пустой путь — убираем обои