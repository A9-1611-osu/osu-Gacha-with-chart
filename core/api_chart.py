"""Chart 相关 JSON API：提交成绩。"""

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .api_gacha import _error, _json_body
from .charts import enter_chart
from .models import Chart


@require_POST
def enter(request, chart_id: int):
    user = request.osu_user
    if user is None:
        return _error("请先登录。", 401)
    data = _json_body(request)
    if data is None:
        return _error("请求格式无效。")
    chart = Chart.objects.filter(id=chart_id).first()
    if chart is None:
        return _error("Chart 不存在。", 404)
    try:
        enter_chart(user, chart, str(data.get("result_link", "")).strip())
    except ValueError as exc:
        return _error(str(exc))
    user.refresh_from_db(fields=["coins"])
    return JsonResponse({"ok": True, "coins": user.coins})
