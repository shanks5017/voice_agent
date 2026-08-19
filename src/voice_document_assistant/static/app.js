document.addEventListener('DOMContentLoaded', () => {
    const chatContainer = document.getElementById('chat-container');
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    const statusText = document.getElementById('connection-status');
    const pulseDot = document.getElementById('pulse-dot');
    
    const startBtn = document.getElementById('start-session-btn');
    const stopBtn = document.getElementById('stop-session-btn');
    const micBtn = document.getElementById('mic-toggle-btn');

    const welcomeState = document.getElementById('welcome-state');
    const voiceVisualizer = document.getElementById('voice-visualizer');

    // Sidebar elements
    const activeFileCard = document.getElementById('active-file-card');
    const activeFilePath = document.getElementById('active-file-path');
    const afcUseBtn = document.getElementById('afc-use-btn');
    const openTabsList = document.getElementById('open-tabs-list');
    
    // Browser elements
    const browserList = document.getElementById('browser-list');
    const browserPath = document.getElementById('browser-path');
    const browserUp = document.getElementById('browser-up');
    const sidebarRefresh = document.getElementById('sidebar-refresh');

    let currentBrowserDir = ""; // Empty string means drives list

    function escapeHtml(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    let ws = new WebSocket(`ws://${window.location.host}/ws`);
    let contextInterval = null;

    ws.onopen = () => {
        statusText.textContent = "Ready";
        fetchContext();
        fetchBrowser(currentBrowserDir);
        
        // Auto-refresh context every 3 seconds for real-time tracking
        if (!contextInterval) {
            contextInterval = setInterval(fetchContext, 3000);
        }
    };

    ws.onclose = () => {
        statusText.textContent = "Offline";
        pulseDot.classList.remove('active');
        if (contextInterval) {
            clearInterval(contextInterval);
            contextInterval = null;
        }
        setTimeout(() => window.location.reload(), 5000);
    };

    let currentAgentMessageDiv = null;
    let visualizerTimeout = null;

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        handleMessage(data);
    };

    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const text = chatInput.value.trim();
        if (!text) return;

        if (welcomeState) welcomeState.style.display = 'none';
        currentAgentMessageDiv = null;

        const msgDiv = document.createElement('div');
        msgDiv.className = 'message user';
        const author = document.createElement('div');
        author.className = 'msg-author';
        author.textContent = 'You';
        const content = document.createElement('div');
        content.className = 'msg-content';
        content.textContent = text;
        msgDiv.appendChild(author);
        msgDiv.appendChild(content);
        chatContainer.appendChild(msgDiv);
        scrollToBottom();

        chatInput.value = '';

        try {
            await fetch('/api/chat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ text: text })
            });
        } catch (err) {
            console.error("Failed to send", err);
        }
    });

    startBtn.addEventListener('click', async () => {
        try { await fetch('/api/start', { method: 'POST' }); } catch(err) {}
    });

    stopBtn.addEventListener('click', async () => {
        try {
            statusText.textContent = "Stopped";
            pulseDot.classList.remove('active');
            appendSystemMessage("Session stopped.");
            await fetch('/api/stop', { method: 'POST' });
            voiceVisualizer.classList.remove('active');
        } catch (err) {}
    });

    micBtn.addEventListener('click', async () => {
        try {
            const res = await fetch('/api/toggle-mic', { method: 'POST' });
            const data = await res.json();
            if (data.muted) {
                micBtn.textContent = 'Mic MUTED';
                micBtn.style.color = 'var(--danger)';
                micBtn.style.borderColor = 'var(--danger)';
            } else {
                micBtn.textContent = 'Mic ON';
                micBtn.style.color = '';
                micBtn.style.borderColor = '';
            }
        } catch (err) {}
    });

    function showVisualizer() {
        voiceVisualizer.classList.add('active');
        if (visualizerTimeout) clearTimeout(visualizerTimeout);
        // Hide after 500ms of no audio/text
        visualizerTimeout = setTimeout(() => {
            voiceVisualizer.classList.remove('active');
        }, 500);
    }

    function handleMessage(data) {
        if (welcomeState) welcomeState.style.display = 'none';

        if (data.type === 'start') {
            statusText.textContent = "Active";
            pulseDot.classList.add('active');
            appendSystemMessage("Session started.");
            currentAgentMessageDiv = null;
        } else if (data.type === 'stop') {
            statusText.textContent = "Stopped";
            pulseDot.classList.remove('active');
            appendSystemMessage(data.message);
            currentAgentMessageDiv = null;
            voiceVisualizer.classList.remove('active');
        } else if (data.type === 'audio_received') {
            showVisualizer(); // Trigger visualizer!
        } else if (data.type === 'text_received') {
            showVisualizer(); // Trigger visualizer while speaking
            if (!currentAgentMessageDiv) {
                const div = document.createElement('div');
                div.className = 'message agent';
                div.innerHTML = `<div class="msg-author">Agent</div><div class="msg-content"></div>`;
                chatContainer.appendChild(div);
                currentAgentMessageDiv = div.querySelector('.msg-content');
                currentAgentMessageDiv.style.whiteSpace = 'pre-wrap';
            }
            currentAgentMessageDiv.textContent += data.message;
            scrollToBottom();
        } else if (data.type === 'tool_call') {
            currentAgentMessageDiv = null;
            const div = document.createElement('div');
            div.className = 'tool-block';
            const name = escapeHtml(data.message.replace('Calling tool: ', ''));
            const pre = document.createElement('pre');
            pre.textContent = JSON.stringify(data.args, null, 2);
            const header = document.createElement('div');
            header.className = 'tool-block-header';
            header.textContent = '🔧 ' + name;
            div.appendChild(header);
            div.appendChild(pre);
            chatContainer.appendChild(div);
            scrollToBottom();
        } else if (data.type === 'tool_call_result') {
            currentAgentMessageDiv = null;
            const div = document.createElement('div');
            div.className = 'tool-block';
            const header = document.createElement('div');
            header.className = 'tool-block-header';
            header.textContent = '✅ Result';
            const pre = document.createElement('pre');
            pre.textContent = data.result;
            div.appendChild(header);
            div.appendChild(pre);
            chatContainer.appendChild(div);
            scrollToBottom();
            
            // Auto refresh sidebar on tool results since state may have changed
            fetchContext();
            fetchBrowser(currentBrowserDir);
        }
    }

    function appendSystemMessage(msg) {
        const div = document.createElement('div');
        div.className = 'message system';
        div.textContent = msg;
        chatContainer.appendChild(div);
        scrollToBottom();
    }

    function scrollToBottom() {
        chatContainer.scrollTop = chatContainer.scrollHeight;
    }

    // --- Sidebar Context ---
    async function fetchContext() {
        try {
            const res = await fetch('/api/context');
            const data = await res.json();
            
            if (data.active_file) {
                activeFileCard.style.display = 'block';
                activeFilePath.textContent = data.active_file;
            } else {
                activeFileCard.style.display = 'none';
            }

            openTabsList.innerHTML = '';
            if (data.open_tabs && data.open_tabs.length > 0) {
                data.open_tabs.forEach(tab => {
                    const el = document.createElement('div');
                    el.className = 'file-item';
                    el.innerHTML = `<span class="file-icon">📄</span><span class="file-name" title="${escapeHtml(tab)}">${escapeHtml(tab.split('\\').pop() || tab)}</span>`;
                    el.onclick = () => askAgentToAnalyze(tab);
                    openTabsList.appendChild(el);
                });
            } else {
                openTabsList.innerHTML = '<span class="sidebar-empty">No tabs detected</span>';
            }
        } catch(err) {
            console.error("Context fetch failed", err);
        }
    }

    afcUseBtn.onclick = () => {
        const p = activeFilePath.textContent;
        if (p) askAgentToAnalyze(p);
    };

    function askAgentToAnalyze(path) {
        if (welcomeState) welcomeState.style.display = 'none';
        
        const q = `Analyze this file: ${path}`;
        
        // Show as user message
        const msgDiv = document.createElement('div');
        msgDiv.className = 'message user';
        const content = document.createElement('div');
        content.className = 'msg-content';
        content.textContent = q;
        msgDiv.appendChild(content);
        chatContainer.appendChild(msgDiv);
        scrollToBottom();

        // Send to agent
        fetch('/api/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text: q })
        }).catch(err => console.error(err));
    }

    // --- Sidebar Browser ---
    async function fetchBrowser(path) {
        try {
            const res = await fetch(`/api/browse?path=${encodeURIComponent(path)}`);
            const data = await res.json();
            
            currentBrowserDir = data.path;
            browserPath.textContent = data.path || "Drives";
            browserPath.title = data.path;

            browserList.innerHTML = '';
            
            if (data.error) {
                browserList.innerHTML = `<span class="sidebar-empty" style="color:var(--danger)">${escapeHtml(data.error)}</span>`;
                return;
            }

            if (data.entries && data.entries.length > 0) {
                data.entries.forEach(ent => {
                    const el = document.createElement('div');
                    el.className = 'file-item';
                    const icon = ent.is_dir ? '📁' : '📄';
                    el.innerHTML = `<span class="file-icon">${icon}</span><span class="file-name" title="${escapeHtml(ent.name)}">${escapeHtml(ent.name)}</span>`;
                    
                    el.onclick = () => {
                        if (ent.is_dir) {
                            fetchBrowser(ent.path);
                        } else {
                            askAgentToAnalyze(ent.path);
                        }
                    };
                    browserList.appendChild(el);
                });
            } else {
                browserList.innerHTML = '<span class="sidebar-empty">Empty directory</span>';
            }
        } catch(err) {
            console.error("Browser fetch failed", err);
        }
    }

    browserUp.onclick = () => {
        if (!currentBrowserDir) return;
        // Simple path parent logic for Windows
        let p = currentBrowserDir.replace(/\\$/, '');
        let lastIdx = p.lastIndexOf('\\');
        if (lastIdx > 2) { // keep drive letter
            fetchBrowser(p.substring(0, lastIdx));
        } else if (lastIdx === 2) { // C:\
            fetchBrowser(p.substring(0, 3)); 
        } else {
            fetchBrowser(""); // Go to root drives
        }
    };

    sidebarRefresh.onclick = () => {
        fetchContext();
        fetchBrowser(currentBrowserDir);
    };

});
