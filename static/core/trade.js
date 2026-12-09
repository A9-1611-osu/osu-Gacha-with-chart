// 交易：发起请求、接受/拒绝/取消。
(function () {
  "use strict";

  function csrfToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  async function postJson(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
      body: JSON.stringify(payload || {}),
    });
    return resp.json();
  }

  function showError(message) {
    const box = document.getElementById("trade-error");
    if (box) box.textContent = message;
  }

  // 交易列表：接受 / 拒绝 / 取消
  document.querySelectorAll(".trade-action-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const data = await postJson(btn.dataset.url);
        if (data.ok) {
          window.location.reload();
        } else {
          showError(data.error || "操作失败。");
          btn.disabled = false;
        }
      } catch {
        showError("网络错误。");
        btn.disabled = false;
      }
    });
  });

  // 发起交易
  const createBtn = document.getElementById("trade-create-btn");
  if (createBtn) {
    createBtn.addEventListener("click", async () => {
      createBtn.disabled = true;
      const checked = (cls) =>
        Array.from(document.querySelectorAll(`.${cls}:checked`)).map((el) => Number(el.value));
      try {
        const data = await postJson("/api/trades/create/", {
          to_user_id: Number(createBtn.dataset.toUserId),
          offer_coins: Number(document.getElementById("offer-coins").value) || 0,
          request_coins: Number(document.getElementById("request-coins").value) || 0,
          offer_card_ids: checked("offer-card"),
          request_card_ids: checked("request-card"),
        });
        if (data.ok) {
          window.alert(data.detail || "交易请求已发送。");
          window.location.href = "/trades/";
        } else {
          showError(data.error || "发送失败。");
          createBtn.disabled = false;
        }
      } catch {
        showError("网络错误。");
        createBtn.disabled = false;
      }
    });
  }
})();
