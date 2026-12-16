const chatList = document.getElementById("chatList");
const messagesContainer = document.getElementById("messages");
const conversation = document.getElementById("conversation");
const welcome = document.getElementById("welcome");
const input = document.getElementById("messageInput");
const sendBtn = document.getElementById("sendBtn");
const newChatBtn = document.getElementById("newChatBtn");
const topbarTitle = document.querySelector(".topbar-title");
const sidebar = document.getElementById("sidebar");

let currentChatId = null;
let isSending = false;


// API REQUEST HELPER

async function api(url, options = {}) {
    const response = await fetch(url, {
        ...options,
        headers: {
            "Content-Type": "application/json",
            ...(options.headers || {})
        }
    });

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Something went wrong.");
    }

    return data;
}


// LOAD CONVERSATION HISTORY

async function loadChats() {
    try {
        const chats = await api("/api/chats");

        chatList.innerHTML = "";

        chats.forEach(chat => {
            const item = document.createElement("div");

            item.className =
                "chat-item" +
                (chat.id === currentChatId ? " active" : "");

            const title = document.createElement("span");
            title.className = "chat-title";
            title.textContent = chat.title;

            const deleteButton = document.createElement("button");
            deleteButton.className = "delete-chat";
            deleteButton.textContent = "×";
            deleteButton.title = "Delete conversation";

            item.appendChild(title);
            item.appendChild(deleteButton);

            title.addEventListener("click", () => {
                openChat(chat.id);
            });

            deleteButton.addEventListener("click", async event => {
                event.stopPropagation();
                await removeChat(chat.id);
            });

            item.addEventListener("click", () => {
                openChat(chat.id);
            });

            chatList.appendChild(item);
        });

    } catch (error) {
        console.error("Unable to load conversations:", error);
    }
}


// CREATE NEW CHAT

async function createNewChat() {
    if (isSending) return;

    try {
        const result = await api("/api/chats", {
            method: "POST",
            body: JSON.stringify({})
        });

        currentChatId = result.id;

        messagesContainer.innerHTML = "";
        messagesContainer.style.display = "none";
        welcome.style.display = "block";

        topbarTitle.textContent = "New conversation";

        input.value = "";
        input.focus();

        await loadChats();

    } catch (error) {
        alert(error.message);
    }
}


// OPEN EXISTING CHAT

async function openChat(chatId) {
    if (isSending) return;

    try {
        const messages = await api(
            `/api/chats/${chatId}/messages`
        );

        currentChatId = chatId;

        messagesContainer.innerHTML = "";

        welcome.style.display = "none";
        messagesContainer.style.display = "block";

        messages.forEach(message => {
            addMessage(message.role, message.content);
        });

        topbarTitle.textContent = "Conversation";

        await loadChats();

        scrollToBottom();

        sidebar.classList.remove("open");

    } catch (error) {
        alert(error.message);
    }
}


// DELETE CHAT

async function removeChat(chatId) {
    if (isSending) return;

    if (!confirm("Delete this conversation permanently?")) {
        return;
    }

    try {
        await api(`/api/chats/${chatId}`, {
            method: "DELETE"
        });

        if (currentChatId === chatId) {
            currentChatId = null;
            messagesContainer.innerHTML = "";
            messagesContainer.style.display = "none";
            welcome.style.display = "block";
            topbarTitle.textContent = "New conversation";
        }

        await loadChats();

    } catch (error) {
        alert(error.message);
    }
}


// DISPLAY MESSAGE

function addMessage(role, content) {
    welcome.style.display = "none";
    messagesContainer.style.display = "block";

    const message = document.createElement("div");
    message.className = `message ${role}`;

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = role === "user" ? "Y" : "P";

    const messageBody = document.createElement("div");
    messageBody.className = "message-content";

    const roleName = document.createElement("div");
    roleName.className = "message-role";
    roleName.textContent = role === "user" ? "You" : "PowerGame AI";

    const text = document.createElement("div");
    text.textContent = content;

    messageBody.appendChild(roleName);
    messageBody.appendChild(text);

    message.appendChild(avatar);
    message.appendChild(messageBody);

    messagesContainer.appendChild(message);

    return message;
}


// SHOW TYPING INDICATOR

function showTyping() {
    const message = document.createElement("div");
    message.className = "message assistant";
    message.id = "typingMessage";

    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.textContent = "P";

    const body = document.createElement("div");
    body.className = "message-content";

    const role = document.createElement("div");
    role.className = "message-role";
    role.textContent = "PowerGame AI";

    const typing = document.createElement("div");
    typing.className = "typing";
    typing.textContent = "Thinking...";

    body.appendChild(role);
    body.appendChild(typing);

    message.appendChild(avatar);
    message.appendChild(body);

    messagesContainer.appendChild(message);

    scrollToBottom();
}


// SEND MESSAGE

async function sendMessage() {
    const message = input.value.trim();

    if (!message || isSending) return;

    isSending = true;
    sendBtn.disabled = true;

    try {
        // Automatically create a conversation when needed.
        if (!currentChatId) {
            const result = await api("/api/chats", {
                method: "POST",
                body: JSON.stringify({})
            });

            currentChatId = result.id;
        }

        const chatId = currentChatId;

        input.value = "";
        resizeInput();

        addMessage("user", message);

        showTyping();
        scrollToBottom();

        const result = await api("/api/chat", {
            method: "POST",
            body: JSON.stringify({
                chat_id: chatId,
                message: message
            })
        });

        const typing = document.getElementById("typingMessage");

        if (typing) {
            typing.remove();
        }

        addMessage("assistant", result.answer);

        topbarTitle.textContent = result.title;

        await loadChats();

    } catch (error) {
        const typing = document.getElementById("typingMessage");

        if (typing) {
            typing.remove();
        }

        addMessage("assistant", error.message)
            .querySelector(".message-content")
            .classList.add("error");

    } finally {
        isSending = false;
        sendBtn.disabled = false;
        input.focus();
        scrollToBottom();
    }
}


// SCROLL TO LATEST MESSAGE

function scrollToBottom() {
    conversation.scrollTop = conversation.scrollHeight;
}


// AUTO RESIZE MESSAGE INPUT

function resizeInput() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 180) + "px";
}

input.addEventListener("input", resizeInput);


// KEYBOARD SHORTCUTS

input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
});


// BUTTON EVENTS

sendBtn.addEventListener("click", sendMessage);

newChatBtn.addEventListener("click", createNewChat);

document.getElementById("mobileMenu").addEventListener("click", () => {
    sidebar.classList.toggle("open");
});


// SUGGESTED PROMPTS

document.querySelectorAll(".suggestion").forEach(button => {
    button.addEventListener("click", () => {
        input.value = button.dataset.prompt;
        resizeInput();
        input.focus();
    });
});


// INITIALIZE APPLICATION

async function initialize() {
    await loadChats();
    input.focus();
}

initialize();