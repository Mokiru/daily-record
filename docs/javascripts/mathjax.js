window.MathJax = {
  tex: {
    inlineMath: [["\\(", "\\)"]],
    displayMath: [["\\[", "\\]"]],
    processEscapes: true,
    processEnvironments: true,
    // 旧博客论文体公式里的自定义宏
    macros: {
      set: ["\\left\\{#1\\right\\}", 1]
    }
  },
  options: {
    ignoreHtmlClass: "material|highlight",
    processHtmlClass: "arithmatex"
  }
};
document$.subscribe(() => {
  if (window.MathJax && MathJax.typesetPromise) MathJax.typesetPromise();
});
