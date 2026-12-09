from django.urls import path

from . import api, api_admin, api_gacha, api_trade, views

urlpatterns = [
    path("", views.mappools, name="mappools"),
    path("mappools/<int:pool_id>/", views.mappool_detail, name="mappool_detail"),
    path("mappools/new/", views.mappool_form, name="new_mappool"),
    path("mappools/<int:pool_id>/edit/", views.mappool_form, name="edit_mappool"),
    path("login/", views.login_page, name="login"),
    path("auth/osu/", views.osu_auth, name="osu_auth"),
    path("auth/osu/callback/", views.osu_callback, name="osu_callback"),
    path("auth/logout/", views.logout, name="logout"),
    path("dev-login/", views.dev_login, name="dev_login"),
    path("api/mappools/save/", api.save_mappool, name="api_save_mappool"),
    path(
        "api/mappools/<int:pool_id>/delete/",
        api.delete_mappool,
        name="api_delete_mappool",
    ),
    path(
        "api/mappools/<int:pool_id>/favorite/",
        api.toggle_favorite,
        name="api_toggle_favorite",
    ),
    path(
        "api/mappools/<int:pool_id>/recommend/",
        api.toggle_recommend,
        name="api_toggle_recommend",
    ),
    path(
        "api/mappools/<int:pool_id>/reviews/",
        api.submit_review,
        name="api_submit_review",
    ),
    path(
        "api/mappools/<int:pool_id>/note/",
        api.update_note,
        name="api_update_note",
    ),
    path("api/beatmap-lookup/", api.beatmap_lookup, name="api_beatmap_lookup"),
    path("gacha/", views.gacha_page, name="gacha"),
    path("shop/", views.shop_page, name="shop"),
    path("tasks/", views.tasks_page, name="tasks"),
    path("collection/", views.collection_page, name="collection"),
    path("api/gacha/buy/", api_gacha.buy_pack, name="api_buy_pack"),
    path("api/gacha/open/", api_gacha.open_user_pack, name="api_open_pack"),
    path("api/gacha/claim/", api_gacha.claim, name="api_claim_task"),
    path("api/gacha/custom/", api_gacha.custom_card, name="api_custom_card"),
    path("console/", views.admin_console, name="admin_console"),
    path("api/admin/grant-card/", api_admin.grant_card, name="api_admin_grant_card"),
    path("api/admin/create-card/", api_admin.create_card, name="api_admin_create_card"),
    path("api/admin/give-coins/", api_admin.give_coins, name="api_admin_give_coins"),
    path("users/", views.users_page, name="users"),
    path("users/<int:user_id>/", views.user_profile, name="user_profile"),
    path("trades/", views.trades_page, name="trades"),
    path("trades/new/<int:user_id>/", views.trade_new, name="trade_new"),
    path("api/trades/create/", api_trade.create_trade, name="api_create_trade"),
    path(
        "api/trades/<int:trade_id>/accept/",
        api_trade.accept_trade,
        name="api_accept_trade",
    ),
    path(
        "api/trades/<int:trade_id>/decline/",
        api_trade.decline_trade,
        name="api_decline_trade",
    ),
    path(
        "api/trades/<int:trade_id>/cancel/",
        api_trade.cancel_trade,
        name="api_cancel_trade",
    ),
]
