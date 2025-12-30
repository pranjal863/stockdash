const signUpButton = document.getElementById("signUp")
const signInButton = document.getElementById("signIn")
const container = document.getElementById("container")

signUpButton.addEventListener("click", () => {
  container.classList.add("right-panel-active")
})

signInButton.addEventListener("click", () => {
  container.classList.remove("right-panel-active")
})

(function () {
  const KEY = "theme"
  const root = document.documentElement

  function applyTheme(theme) {
    root.setAttribute("data-theme", theme)
    const isDark = theme === "dark"
    // Update all toggle icons
    document.querySelectorAll(".theme-toggle i").forEach((icon) => {
      icon.classList.toggle("fa-sun", isDark)
      icon.classList.toggle("fa-moon", !isDark)
    })
  }

  // Initialize theme from localStorage
  const saved = localStorage.getItem(KEY) || "light"
  applyTheme(saved)

  // Wire up all theme toggle buttons
  document.querySelectorAll(".theme-toggle").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark"
      localStorage.setItem(KEY, next)
      applyTheme(next)
    })
  })
})()
