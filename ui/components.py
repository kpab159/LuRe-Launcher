import flet as ft
from core.game import Game
from .images import image_src


class GameCard(ft.Container):
    # Размеры плашки обложки.
    CARD_WIDTH = 200
    COVER_HEIGHT = 120

    def __init__(self, game: Game, on_launch, on_edit, on_delete):
        super().__init__()
        self.game = game

        # Верхняя часть (обложка). Локальный путь превращаем в base64,
        # URL оставляем как есть.
        src = image_src(game.cover)
        cover_content = None
        if src:
            cover_content = ft.Image(
                src=src,
                width=self.CARD_WIDTH,
                height=self.COVER_HEIGHT,
                fit=ft.BoxFit.COVER,
                filter_quality=ft.FilterQuality.HIGH,
                border_radius=ft.BorderRadius.only(top_left=10, top_right=10),
                error_content=ft.Container(
                    alignment=ft.Alignment.CENTER,
                    content=ft.Icon(ft.Icons.SPORTS_ESPORTS, size=48,
                                    color=ft.Colors.WHITE_24),
                ),
            )

        cover_image = ft.Container(
            content=cover_content or ft.Icon(ft.Icons.SPORTS_ESPORTS, size=64,
                                             color=ft.Colors.WHITE_24),
            height=self.COVER_HEIGHT,  # Фиксированная высота обложки
            alignment=ft.Alignment.CENTER,
            bgcolor=ft.Colors.BLUE_GREY_800,
            border_radius=ft.BorderRadius.only(top_left=10, top_right=10),
        )

        # Нижняя часть (текст и кнопки)
        info_block = ft.Container(
            padding=ft.Padding.all(10), # Отступы внутри плашки
            content=ft.Column(
                spacing=5,
                controls=[
                    ft.Text(game.name, weight=ft.FontWeight.BOLD, size=14, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    ft.Text(game.genre, size=11, color=ft.Colors.WHITE_54),
                ],
            ),
        )

        # Блок с кнопками
        buttons_row = ft.Row(
            alignment=ft.MainAxisAlignment.SPACE_EVENLY,
            controls=[
                ft.IconButton(ft.Icons.PLAY_ARROW, icon_color=ft.Colors.GREEN_400, tooltip="Запустить", on_click=lambda e: on_launch(game.id)),
                ft.IconButton(ft.Icons.EDIT, icon_color=ft.Colors.BLUE_200, tooltip="Изменить", on_click=lambda e: on_edit(game.id)),
                ft.IconButton(ft.Icons.DELETE, icon_color=ft.Colors.RED_300, tooltip="Удалить", on_click=lambda e: on_delete(game.id)),
            ],
        )

        # Собираем карточку вместе
        self.content = ft.Column(
            spacing=0, # Убираем расстояние между обложкой и текстом
            controls=[
                cover_image,
                info_block,
                buttons_row,
            ],
        )
        
        self.bgcolor = ft.Colors.BLUE_GREY_900
        self.border_radius = 10
        self.width = self.CARD_WIDTH
        # Добавляем отступы, чтобы карточка не прилипала к другим
        self.margin = 5 
        self.shadow = ft.BoxShadow(blur_radius=8, color=ft.Colors.BLACK_45)