// Chart 详情页：提交成绩。
(function () {
  "use strict";

  const btn = document.getElementById("chart-enter-btn");
  if (!btn) return;

  function csrfToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    const errorBox = document.getElementById("chart-error");
    try {
      const resp = await fetch(`/api/charts/${btn.dataset.chartId}/enter/`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
        body: JSON.stringify({
          result_link: document.getElementById("chart-result-link").value.trim(),
        }),
      });
      const data = await resp.json();
      if (data.ok) {
        window.alert("提交成功，参与奖励 +🪙 10 已发放。");
        window.location.reload();
      } else {
        errorBox.textContent = data.error || "提交失败。";
        btn.disabled = false;
      }
    } catch {
      errorBox.textContent = "网络错误。";
      btn.disabled = false;
    }
  });
})();
