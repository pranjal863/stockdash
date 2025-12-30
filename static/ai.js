// ai.js - Enhanced with better UX and interactions

let isProcessing = false

// Character counter
const questionTextarea = document.getElementById("question")
const charCount = document.getElementById("charCount")

questionTextarea.addEventListener("input", () => {
  charCount.textContent = questionTextarea.value.length
})

// Fill question from suggestion chips
function fillQuestion(text) {
  questionTextarea.value = text
  questionTextarea.focus()
  charCount.textContent = text.length

  // Add a little animation
  questionTextarea.style.transform = "scale(1.02)"
  setTimeout(() => {
    questionTextarea.style.transform = "scale(1)"
  }, 200)
}

// Main AI function with enhanced UX
async function askAI() {
  if (isProcessing) return

  const question = questionTextarea.value.trim()
  const level = document.getElementById("level").value
  const responseSection = document.getElementById("responseSection")
  const responseDiv = document.getElementById("response")
  const askBtn = document.getElementById("askBtn")

  // Validation
  if (!question) {
    shakeElement(questionTextarea)
    showNotification("Please enter a question!", "error")
    return
  }

  // Start processing
  isProcessing = true
  askBtn.disabled = true
  askBtn.classList.add("loading")

  // Show response section
  responseSection.classList.remove("hidden")

  // Typing effect for "Thinking..."
  responseDiv.classList.add("typing")
  await typeText(responseDiv, "Analyzing your question", 50)

  try {
    const res = await fetch("/ai/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, level }),
    })

    if (!res.ok) {
      throw new Error(`HTTP error! status: ${res.status}`)
    }

    const data = await res.json()

    // Display response with typing effect
    responseDiv.classList.remove("typing")
    const answer = data.answer || "No response received."

    // Clear and type new response
    responseDiv.textContent = ""
    await typeText(responseDiv, answer, 20)

    showNotification("Response received!", "success")
  } catch (err) {
    console.error("Error:", err)
    responseDiv.classList.remove("typing")
    responseDiv.innerHTML = `
      <div style="color: #ef4444;">
        <strong>⚠️ Connection Error</strong><br>
        Failed to contact AI service. Please check your connection and try again.
      </div>
    `
    showNotification("Failed to contact AI service", "error")
  } finally {
    isProcessing = false
    askBtn.disabled = false
    askBtn.classList.remove("loading")
  }
}

// Typing effect function
async function typeText(element, text, speed) {
  element.textContent = ""
  for (let i = 0; i < text.length; i++) {
    element.textContent += text.charAt(i)
    await sleep(speed)
  }
}

// Sleep utility
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

// Copy response to clipboard
async function copyResponse() {
  const responseText = document.getElementById("response").textContent

  try {
    await navigator.clipboard.writeText(responseText)
    showNotification("Copied to clipboard!", "success")

    // Animate copy button
    const copyBtn = document.querySelector(".copy-button")
    copyBtn.style.transform = "scale(0.95)"
    setTimeout(() => {
      copyBtn.style.transform = "scale(1)"
    }, 150)
  } catch (err) {
    console.error("Failed to copy:", err)
    showNotification("Failed to copy", "error")
  }
}

// Shake animation for validation
function shakeElement(element) {
  element.style.animation = "shake 0.5s"
  setTimeout(() => {
    element.style.animation = ""
  }, 500)
}

// Add shake animation to CSS dynamically
const style = document.createElement("style")
style.textContent = `
  @keyframes shake {
    0%, 100% { transform: translateX(0); }
    25% { transform: translateX(-10px); }
    75% { transform: translateX(10px); }
  }
`
document.head.appendChild(style)

// Notification system
function showNotification(message, type = "info") {
  const notification = document.createElement("div")
  notification.textContent = message
  notification.style.cssText = `
    position: fixed;
    top: 20px;
    right: 20px;
    padding: 1rem 1.5rem;
    background: ${type === "success" ? "#10b981" : type === "error" ? "#ef4444" : "#6366f1"};
    color: white;
    border-radius: 10px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.3);
    z-index: 1000;
    animation: slideInRight 0.3s ease-out;
    font-weight: 500;
  `

  document.body.appendChild(notification)

  setTimeout(() => {
    notification.style.animation = "slideOutRight 0.3s ease-out"
    setTimeout(() => {
      document.body.removeChild(notification)
    }, 300)
  }, 3000)
}

// Add notification animations
const notifStyle = document.createElement("style")
notifStyle.textContent = `
  @keyframes slideInRight {
    from {
      transform: translateX(400px);
      opacity: 0;
    }
    to {
      transform: translateX(0);
      opacity: 1;
    }
  }
  
  @keyframes slideOutRight {
    from {
      transform: translateX(0);
      opacity: 1;
    }
    to {
      transform: translateX(400px);
      opacity: 0;
    }
  }
`
document.head.appendChild(notifStyle)

// Allow Enter key to submit (Shift+Enter for new line)
questionTextarea.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault()
    askAI()
  }
})

// Add smooth scroll behavior
document.documentElement.style.scrollBehavior = "smooth"

console.log("🚀 Stock AI Assistant loaded successfully!")
