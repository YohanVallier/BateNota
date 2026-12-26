/**
 * Reusable quiz widget with export/copy summary for chat handoff.
 * Markup: .quiz[data-quiz] > .q[data-answer="0|1|2"] > label > input[type=radio]
 */
(function () {
  function cleanText(text) {
    return (text || "").replace(/\s+/g, " ").trim();
  }

  function pageSlug() {
    const file = window.location.pathname.split("/").pop() || "exercicio";
    return file.replace(/\.html?$/i, "");
  }

  function buildSummary(results, correct) {
    const title = cleanText(document.title) || "Exercício";
    const lines = [title, `Placar: ${correct} de ${results.length}`, ""];
    results.forEach((item, index) => {
      lines.push(
        `${index + 1}. ${item.prompt} -> ${item.status} | Marcou: ${item.choice}`
      );
    });
    return lines.join("\n");
  }

  function saveLocal(summary) {
    try {
      window.localStorage.setItem(`batenota-quiz:${pageSlug()}`, summary);
    } catch (_) {
      // Alguns navegadores restringem localStorage em file://.
    }
  }

  function ensureExportBox(quiz) {
    let box = quiz.querySelector(".quiz-export");
    if (box) return box;

    box = document.createElement("div");
    box.className = "quiz-export";

    const actions = document.createElement("div");
    actions.className = "quiz-export-actions";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "export-btn primary";
    copyBtn.textContent = "Copiar respostas para o chat";

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "export-btn secondary";
    saveBtn.textContent = "Guardar respostas (.txt)";

    const status = document.createElement("span");
    status.className = "export-status";
    status.setAttribute("aria-live", "polite");

    const textarea = document.createElement("textarea");
    textarea.className = "export-text";
    textarea.readOnly = true;
    textarea.rows = 6;
    textarea.setAttribute("aria-label", "Resumo das respostas para colar no chat");
    textarea.addEventListener("focus", () => textarea.select());

    copyBtn.addEventListener("click", async () => {
      const text = textarea.value;
      if (!text) return;
      let copied = false;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        try {
          await navigator.clipboard.writeText(text);
          copied = true;
        } catch (_) {
          copied = false;
        }
      }
      if (!copied) {
        textarea.focus();
        textarea.select();
        try {
          copied = document.execCommand("copy");
        } catch (_) {
          copied = false;
        }
      }
      status.textContent = copied
        ? "Copiado! Cole aqui no chat."
        : "Texto selecionado abaixo — pressione Ctrl+C para copiar.";
    });

    saveBtn.addEventListener("click", () => {
      const text = textarea.value;
      if (!text) return;
      const blob = new Blob([text + "\n"], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `respostas-${pageSlug()}.txt`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      status.textContent = `Arquivo respostas-${pageSlug()}.txt salvo.`;
    });

    actions.appendChild(copyBtn);
    actions.appendChild(saveBtn);
    box.appendChild(actions);
    box.appendChild(status);
    box.appendChild(textarea);
    quiz.appendChild(box);
    return box;
  }

  function grade(quiz) {
    const questions = quiz.querySelectorAll(".q");
    const defaultOk = quiz.dataset.ok || "Correto.";
    const defaultBad = quiz.dataset.bad || "Revise a explicação acima e tente novamente.";
    let correct = 0;
    const results = [];

    questions.forEach((q) => {
      const expected = Number(q.dataset.answer);
      const chosen = q.querySelector('input[type="radio"]:checked');
      const feedback = q.querySelector(".feedback");
      const promptEl = q.querySelector(".prompt");
      const prompt = cleanText(promptEl ? promptEl.textContent : "");

      if (!chosen) {
        if (feedback) {
          feedback.textContent = "Escolha uma opção.";
          feedback.className = "feedback bad";
        }
        results.push({
          prompt,
          status: "SEM RESPOSTA",
          choice: "nenhuma opção marcada",
        });
        return;
      }

      const label = chosen.closest("label");
      const choiceText = cleanText(label ? label.textContent : chosen.value);
      const idx = Number(chosen.value);
      if (idx === expected) {
        if (feedback) {
          feedback.textContent = q.dataset.ok || defaultOk;
          feedback.className = "feedback ok";
        }
        correct += 1;
        results.push({ prompt, status: "ACERTOU", choice: choiceText });
      } else {
        if (feedback) {
          feedback.textContent = q.dataset.bad || defaultBad;
          feedback.className = "feedback bad";
        }
        results.push({ prompt, status: "ERROU", choice: choiceText });
      }
    });

    const score = quiz.querySelector(".score");
    if (score) {
      score.textContent = `Placar: ${correct} de ${questions.length}`;
    }

    const summary = buildSummary(results, correct);
    saveLocal(summary);
    const box = ensureExportBox(quiz);
    const textarea = box.querySelector(".export-text");
    const status = box.querySelector(".export-status");
    if (textarea) {
      textarea.value = summary;
      textarea.rows = Math.min(12, Math.max(5, results.length + 3));
    }
    if (status) {
      status.textContent =
        "Resumo gerado abaixo — clique em Copiar ou Guardar para enviar no chat.";
    }
  }

  document.querySelectorAll("[data-quiz]").forEach((quiz) => {
    const btn = quiz.querySelector("button.check");
    if (btn) {
      btn.addEventListener("click", () => grade(quiz));
    }
  });
})();
