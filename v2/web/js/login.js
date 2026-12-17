const form = document.getElementById("form");
const error = document.getElementById("error");

form.onsubmit = async (event) => {
  event.preventDefault();
  const button = document.getElementById("go");
  button.disabled = true;
  error.hidden = true;
  try {
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        wifi_password: document.getElementById("wifi").value,
        name: document.getElementById("name").value,
        password: document.getElementById("password").value,
        create: document.getElementById("create").checked,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    location.href = "/";
  } catch (problem) {
    error.textContent = problem.message;
    error.hidden = false;
    button.disabled = false;
  }
};
