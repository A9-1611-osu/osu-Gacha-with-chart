// 首页筛选栏：内容更新后自动提交，无需点击按钮。
(function () {
  "use strict";
  const form = document.querySelector(".pool-filter");
  if (!form) return;

  let timer = null;
  const submit = () => form.requestSubmit ? form.requestSubmit() : form.submit();

  form.querySelectorAll('input[type="search"], input[type="number"]').forEach((input) => {
    input.addEventListener("input", () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(submit, 500);
    });
  });
  form.querySelectorAll("select, input[type=checkbox]").forEach((el) => {
    el.addEventListener("change", submit);
  });
})();
