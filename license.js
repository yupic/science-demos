(() => {
  const license = document.getElementById("license");
  function showLicense() {
    license.open = true;
  }
  document.querySelector(".license-badge").addEventListener("click", showLicense);
  if (location.hash === "#license") showLicense();

  const credit = license.querySelector(".attribution");
  const plain = credit.cloneNode(true);
  for (const link of plain.querySelectorAll("a")) {
    link.replaceWith(`${link.textContent} (${link.href})`);
  }

  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Скопировать";
  button.title = "Скопировать подпись со ссылками на оригинал и лицензию";
  button.setAttribute("aria-live", "polite");
  license.querySelector(".attribution-heading").append(button);

  let resetTimer;
  button.addEventListener("click", async () => {
    clearTimeout(resetTimer);
    license.querySelector(".copy-fallback")?.remove();
    try {
      if (navigator.clipboard?.write && window.ClipboardItem) {
        await navigator.clipboard.write([new ClipboardItem({
          "text/html": new Blob([credit.innerHTML], {type: "text/html"}),
          "text/plain": new Blob([plain.textContent], {type: "text/plain"})
        })]);
      } else {
        await navigator.clipboard.writeText(plain.textContent);
      }
      button.textContent = "Скопировано";
      resetTimer = setTimeout(() => { button.textContent = "Скопировать"; }, 2000);
    } catch {
      button.textContent = "Скопировать";
      const help = document.createElement("p");
      help.className = "copy-fallback";
      const field = document.createElement("textarea");
      field.readOnly = true;
      field.rows = 5;
      field.value = plain.textContent;
      field.setAttribute("aria-label", "Подпись со ссылками");
      help.append("Не удалось скопировать автоматически. Скопируйте выделенную подпись вручную.", field);
      credit.after(help);
      field.focus();
      field.select();
    }
  });
})();
