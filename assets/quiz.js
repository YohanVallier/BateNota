/**
 * Minimal quiz widget for lessons.
 * Markup: .quiz[data-quiz] > .q[data-answer="0|1|2"] > label > input[type=radio]
 * Options must stay equal length; correct index varies per question.
 */
(function () {
  function grade(quiz) {
    const questions = quiz.querySelectorAll(".q");
    let correct = 0;
    questions.forEach((q) => {
      const expected = Number(q.dataset.answer);
      const chosen = q.querySelector('input[type="radio"]:checked');
      const feedback = q.querySelector(".feedback");
      if (!feedback) return;
      if (!chosen) {
        feedback.textContent = "Escolha uma opção.";
        feedback.className = "feedback bad";
        return;
      }
      const idx = Number(chosen.value);
      if (idx === expected) {
        feedback.textContent = "Certo — você usou o mapa, não o feeling.";
        feedback.className = "feedback ok";
        correct += 1;
      } else {
        feedback.textContent =
          "Ainda não. Volte à tabela de pastas e tente de novo.";
        feedback.className = "feedback bad";
      }
    });
    const score = quiz.querySelector(".score");
    if (score) {
      score.textContent = `Placar: ${correct} de ${questions.length}`;
    }
  }

  document.querySelectorAll("[data-quiz]").forEach((quiz) => {
    const btn = quiz.querySelector("button.check");
    if (btn) {
      btn.addEventListener("click", () => grade(quiz));
    }
  });
})();
