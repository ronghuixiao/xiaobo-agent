"""Web 聊天 API 端点

提供 Web 聊天功能，与微信共享同一套对话记忆。
- POST /api/chat — 发送消息，获取回复
- GET /api/chat/history — 获取对话历史
- GET /chat — 聊天页面
"""
import json
import logging
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from src.companion.evolution import is_control

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    """聊天请求"""
    message: str
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    """聊天响应"""
    reply: str
    session_id: str


# 全局引用（由 main.py 注入）
_handler = None
_memory = None
_detect_task_list = None


def init_chat(handler, memory, detect_task_list=None):
    """初始化聊天模块的依赖引用"""
    global _handler, _memory, _detect_task_list
    _handler = handler
    _memory = memory
    _detect_task_list = detect_task_list


CHAT_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>小柏 - 聊天</title>
<style>
:root {
  --primary: #6366f1;
  --primary-dark: #4f46e5;
  --primary-light: #e0e7ff;
  --bg: #f8fafc;
  --card: #ffffff;
  --text: #1e293b;
  --text-secondary: #64748b;
  --text-muted: #94a3b8;
  --border: #e2e8f0;
  --border-light: #f1f5f9;
  --user-bubble: linear-gradient(135deg, #6366f1, #8b5cf6);
  --user-text: #ffffff;
  --bot-bubble: #ffffff;
  --bot-text: #1e293b;
  --shadow-sm: 0 1px 2px rgba(0,0,0,0.05);
  --shadow: 0 4px 6px -1px rgba(0,0,0,0.1), 0 2px 4px -2px rgba(0,0,0,0.1);
  --shadow-lg: 0 10px 15px -3px rgba(0,0,0,0.1), 0 4px 6px -4px rgba(0,0,0,0.1);
  --radius-sm: 8px;
  --radius: 12px;
  --radius-lg: 20px;
  --radius-full: 9999px;
}

/* 深色模式 */
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f172a;
    --card: #1e293b;
    --text: #f1f5f9;
    --text-secondary: #94a3b8;
    --text-muted: #64748b;
    --border: #334155;
    --border-light: #1e293b;
    --bot-bubble: #1e293b;
    --bot-text: #f1f5f9;
    --shadow-sm: 0 1px 2px rgba(0,0,0,0.2);
    --shadow: 0 4px 6px -1px rgba(0,0,0,0.3), 0 2px 4px -2px rgba(0,0,0,0.2);
    --shadow-lg: 0 10px 15px -3px rgba(0,0,0,0.3), 0 4px 6px -4px rgba(0,0,0,0.2);
  }
}
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { height: 100%; }
body {
  font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
  background: var(--bg);
  color: var(--text);
  display: flex;
  flex-direction: column;
  height: 100%;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

/* Header */
.header {
  background: var(--card);
  border-bottom: 1px solid var(--border);
  padding: 16px 20px;
  display: flex;
  align-items: center;
  gap: 14px;
  flex-shrink: 0;
  box-shadow: var(--shadow-sm);
  z-index: 10;
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
}
.header-avatar {
  width: 44px; height: 44px;
  border-radius: var(--radius-full);
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  display: flex; align-items: center; justify-content: center;
  font-size: 22px; color: white; flex-shrink: 0;
  box-shadow: 0 0 0 3px var(--primary-light);
}
.header-info h1 { font-size: 16px; font-weight: 600; }
.session-select {
  margin-left: auto; max-width: 42vw; padding: 8px 10px;
  border-radius: 10px; border: 1px solid var(--border);
  font: inherit; font-size: 14px; color: var(--text); background: var(--card);
}
.header-info p { font-size: 12px; color: var(--text-secondary); margin-top: 2px; }
.header-status {
  margin-left: auto;
  display: flex; align-items: center; gap: 6px;
  font-size: 12px; color: #48bb78;
}
.status-dot {
  width: 8px; height: 8px; border-radius: 50%; background: #48bb78;
  animation: pulse 2s infinite;
}
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

/* Chat Area */
.chat-area {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  scroll-behavior: smooth;
  -webkit-overflow-scrolling: touch;
}

/* Welcome */
.welcome {
  text-align: center;
  padding: 40px 20px;
  color: var(--text-secondary);
}
.welcome-avatar {
  width: 72px; height: 72px;
  border-radius: 50%;
  background: linear-gradient(135deg, #667eea, #764ba2);
  display: flex; align-items: center; justify-content: center;
  font-size: 36px; color: white;
  margin: 0 auto 16px;
}
.welcome h2 { font-size: 20px; color: var(--text); margin-bottom: 8px; }
.welcome p { font-size: 14px; line-height: 1.6; }
.quick-actions {
  display: flex; flex-wrap: wrap; gap: 8px;
  justify-content: center; margin-top: 20px;
}
.quick-btn {
  padding: 8px 16px; border-radius: 20px;
  border: 1px solid var(--border); background: var(--card);
  font-size: 13px; color: var(--text); cursor: pointer;
  transition: all 0.2s;
}
.quick-btn:hover { border-color: var(--primary); color: var(--primary); background: #f0f0ff; }

/* Messages */
.message {
  display: flex;
  gap: 10px;
  max-width: 85%;
  animation: fadeIn 0.3s ease;
}
@keyframes fadeIn {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: translateY(0); }
}
.message.user {
  align-self: flex-end;
  flex-direction: row-reverse;
}
.message.assistant {
  align-self: flex-start;
}
.msg-avatar {
  width: 34px; height: 34px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 16px; color: white; flex-shrink: 0;
  margin-top: 2px;
}
.message.user .msg-avatar {
  background: linear-gradient(135deg, #667eea, #764ba2);
}
.message.assistant .msg-avatar {
  background: linear-gradient(135deg, #48bb78, #38a169);
}
.msg-bubble {
  padding: 14px 18px;
  border-radius: var(--radius-lg);
  line-height: 1.7;
  font-size: 14.5px;
  word-break: break-word;
  white-space: pre-wrap;
  position: relative;
}
.message.user .msg-bubble {
  background: var(--user-bubble);
  color: var(--user-text);
  border-bottom-right-radius: var(--radius-sm);
  box-shadow: 0 2px 8px rgba(99, 102, 241, 0.3);
}
.message.assistant .msg-bubble {
  background: var(--bot-bubble);
  color: var(--bot-text);
  border-bottom-left-radius: var(--radius-sm);
  box-shadow: var(--shadow);
  border: 1px solid var(--border-light);
}
.msg-time {
  font-size: 11px;
  color: var(--text-secondary);
  margin-top: 4px;
  text-align: right;
}
.message.assistant .msg-time {
  text-align: left;
}

/* Typing indicator */
.typing {
  display: flex; gap: 4px; padding: 12px 16px;
  align-items: center;
}
.typing-dot {
  width: 8px; height: 8px; border-radius: 50%;
  background: #a0aec0;
  animation: typingBounce 1.4s infinite;
}
.typing-dot:nth-child(2) { animation-delay: 0.2s; }
.typing-dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes typingBounce {
  0%, 60%, 100% { transform: translateY(0); }
  30% { transform: translateY(-6px); }
}

/* Input Area */
.input-area {
  background: var(--card);
  border-top: 1px solid var(--border);
  padding: 12px 16px;
  flex-shrink: 0;
  padding-bottom: max(12px, env(safe-area-inset-bottom));
}
.input-wrapper {
  display: flex;
  gap: 10px;
  align-items: flex-end;
  max-width: 800px;
  margin: 0 auto;
}
#msg-input {
  flex: 1;
  border: 2px solid var(--border);
  border-radius: var(--radius-full);
  padding: 12px 20px;
  font-size: 15px;
  font-family: inherit;
  resize: none;
  outline: none;
  max-height: 120px;
  min-height: 48px;
  line-height: 1.5;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  background: var(--bg);
  color: var(--text);
}
#msg-input:focus { 
  border-color: var(--primary); 
  box-shadow: 0 0 0 4px var(--primary-light);
  background: var(--card);
}
#msg-input::placeholder {
  color: var(--text-muted);
}
#msg-input:focus { border-color: var(--primary); }
#send-btn {
  width: 48px; height: 48px;
  border-radius: var(--radius-full);
  border: none;
  background: var(--primary);
  color: white;
  font-size: 20px;
  cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  flex-shrink: 0;
  box-shadow: 0 2px 8px rgba(99, 102, 241, 0.4);
}
#send-btn:hover { 
  background: var(--primary-dark); 
  transform: scale(1.08);
  box-shadow: 0 4px 12px rgba(99, 102, 241, 0.5);
}
#send-btn:active { transform: scale(0.95); }
#send-btn:disabled { 
  background: var(--text-muted); 
  cursor: not-allowed; 
  transform: none;
  box-shadow: none;
}

/* Error toast */
.toast {
  position: fixed; top: 20px; left: 50%; transform: translateX(-50%);
  background: #e53e3e; color: white;
  padding: 10px 20px; border-radius: 8px;
  font-size: 13px; z-index: 100;
  opacity: 0; transition: opacity 0.3s;
  pointer-events: none;
}
.toast.show { opacity: 1; }

/* 滚动条美化 */
.chat-area::-webkit-scrollbar {
  width: 6px;
}
.chat-area::-webkit-scrollbar-track {
  background: transparent;
}
.chat-area::-webkit-scrollbar-thumb {
  background: var(--text-muted);
  border-radius: 3px;
}
.chat-area::-webkit-scrollbar-thumb:hover {
  background: var(--text-secondary);
}

/* 消息动画增强 */
@keyframes slideInLeft {
  from { opacity: 0; transform: translateX(-20px); }
  to { opacity: 1; transform: translateX(0); }
}
@keyframes slideInRight {
  from { opacity: 0; transform: translateX(20px); }
  to { opacity: 1; transform: translateX(0); }
}
@keyframes scaleIn {
  from { opacity: 0; transform: scale(0.9); }
  to { opacity: 1; transform: scale(1); }
}
.message.assistant { animation: slideInLeft 0.4s cubic-bezier(0.4, 0, 0.2, 1); }
.message.user { animation: slideInRight 0.4s cubic-bezier(0.4, 0, 0.2, 1); }
.welcome { animation: scaleIn 0.5s cubic-bezier(0.4, 0, 0.2, 1); }

/* 快速操作按钮增强 */
.quick-btn {
  padding: 10px 20px;
  border-radius: var(--radius-full);
  border: 1.5px solid var(--border);
  background: var(--card);
  font-size: 13px;
  color: var(--text);
  cursor: pointer;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  font-weight: 500;
}
.quick-btn:hover { 
  border-color: var(--primary); 
  color: var(--primary); 
  background: var(--primary-light);
  transform: translateY(-2px);
  box-shadow: var(--shadow);
}

/* Desktop wider */
@media (min-width: 768px) {
  .chat-area { padding: 24px 32px; }
  .message { max-width: 70%; }
}

/* 移动端优化 */
@media (max-width: 767px) {
  .header { padding: 12px 16px; }
  .header-avatar { width: 36px; height: 36px; font-size: 18px; }
  .header-info h1 { font-size: 15px; }
  .chat-area { padding: 12px; gap: 10px; }
  .message { max-width: 90%; }
  .msg-bubble { padding: 12px 14px; font-size: 14px; }
  .msg-avatar { width: 30px; height: 30px; font-size: 14px; }
  .input-area { padding: 10px 12px; }
  #msg-input { padding: 10px 16px; font-size: 14px; }
  #send-btn { width: 42px; height: 42px; font-size: 18px; }
  .welcome { padding: 24px 16px; }
  .welcome-avatar { width: 56px; height: 56px; font-size: 28px; }
  .welcome h2 { font-size: 18px; }
  .quick-actions { gap: 6px; }
  .quick-btn { padding: 8px 14px; font-size: 12px; }
}

/* 超小屏幕 */
@media (max-width: 374px) {
  .message { max-width: 95%; }
  .msg-bubble { padding: 10px 12px; font-size: 13px; }
  .quick-btn { padding: 6px 12px; font-size: 11px; }
}

/* 打字指示器增强 */
.typing-indicator {
  display: flex;
  gap: 5px;
  padding: 14px 18px;
  align-items: center;
}
.typing-indicator span {
  width: 8px;
  height: 8px;
  border-radius: var(--radius-full);
  background: var(--primary);
  animation: typingBounce 1.4s infinite;
}
.typing-indicator span:nth-child(2) { animation-delay: 0.2s; }
.typing-indicator span:nth-child(3) { animation-delay: 0.4s; }

/* 深色模式下的特殊样式 */
@media (prefers-color-scheme: dark) {
  .message.user .msg-bubble {
    box-shadow: 0 2px 8px rgba(99, 102, 241, 0.2);
  }
  .message.assistant .msg-bubble {
    border-color: var(--border);
  }
  #send-btn {
    box-shadow: 0 2px 8px rgba(99, 102, 241, 0.3);
  }
}
</style>
</head>
<body>

<div class="header">
  <div class="header-avatar">🌟</div>
  <div class="header-info">
    <h1>小柏</h1>
    <p>你的个人数字伙伴</p>
  </div>
  <select class="session-select" id="session-select" aria-label="切换或新建对话">
    <option value="">＋ 新对话</option>
  </select>
  <button id="import-doc" type="button" style="white-space:nowrap;cursor:pointer;border:none;padding:6px;border-radius:8px">导入</button>
  <input type="file" id="docfile" accept=".pdf,.md,.markdown" hidden>
  <select class="session-select" id="feedback" aria-label="反馈与工具记录">
    <option value="">反馈</option>
    <option value="/资料">我的资料</option>
    <option value="/学习效果">学习效果</option>
    <option value="/学习">学习助手</option>
    <option value="/复习计划">复习计划</option>
    <option value="/学习进度">学习进度</option>
    <option value="/反馈 太长">回复太长</option>
    <option value="/反馈 少翻旧账">少翻旧账</option>
    <option value="/反馈 少追问">少追问</option>
    <option value="/进化">查看偏好</option>
    <option value="/撤回反馈">撤回反馈</option>
    <option value="/轨迹">工具记录</option>
  </select>
</div>

<div class="chat-area" id="chat-area">
  <div class="welcome" id="welcome">
    <div class="welcome-avatar">🌟</div>
    <h2>你好，我是小柏</h2>
    <p>试着说“今天接雨水看了题解才写出来”。<br>导入 PDF 或 Markdown 后，可以说“查一下资料里的快排”。</p>
    <div class="quick-actions">
      <div class="quick-btn" onclick="sendQuick('/帮助')">📖 使用帮助</div>
      <div class="quick-btn" onclick="sendQuick('今日待办')">📝 今日待办</div>
      <div class="quick-btn" onclick="sendQuick('明日待办')">📅 明日待办</div>
      <div class="quick-btn" onclick="sendQuick('/进化')">🌱 我的反馈</div>
    </div>
  </div>
</div>

<div class="input-area">
  <div class="input-wrapper">
    <textarea id="msg-input" rows="1" placeholder="和小柏聊聊，或输入 今日任务：读书，跑步"
      oninput="autoResize(this)" onkeydown="handleKey(event)"></textarea>
    <button id="send-btn" onclick="sendMessage()">➤</button>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const chatArea = document.getElementById('chat-area');
const msgInput = document.getElementById('msg-input');
const sendBtn = document.getElementById('send-btn');
const toast = document.getElementById('toast');

const picker = document.getElementById('session-select');
const feedback = document.getElementById('feedback');
const uploadBtn=document.getElementById('import-doc'), fileInput=document.getElementById('docfile');
uploadBtn.onclick=()=>fileInput.click();
fileInput.onchange=async()=>{
  const f=fileInput.files[0]; if(!f)return;
  fileInput.value='';
  if(f.size>900000)return showToast('文件不能超过 900 KB');
  if(!confirm('导入 '+f.name+'？同名资料会被覆盖。'))return;
  uploadBtn.disabled=true;
  try{
    const res=await fetch('/api/chat/document?name='+encodeURIComponent(f.name),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:f});
    if(!res.ok)throw Error();
    const data=await res.json();
    addMessage('assistant','已导入 '+f.name+'，共 '+data.count+' 段。输入 /查资料 关键词 查看原文和出处。');
    scrollToBottom();
  }catch(e){showToast('导入失败，请检查文件名、页数、文件格式和文本层');}
  finally{uploadBtn.disabled=false;}
};
feedback.addEventListener('change' , async () => {
  const command = feedback.value;
  feedback.value = '';
  if (!command || isWaiting) return;
  const draft = msgInput.value;
  msgInput.value = command;
  msgInput.readOnly = true;
  try { await sendMessage(); }
  finally { msgInput.value = draft; msgInput.readOnly = false; autoResize(msgInput); }
});
const welcome = document.getElementById('welcome');
const currentKey = 'xiaobo_session_id';
const listKey = 'xiaobo_session_list';
let sessionId = sessionStorage.getItem(currentKey) ?? localStorage.getItem(currentKey) ?? '';
let isWaiting = false;

// Keep only IDs in browser storage. A tab's active conversation stays independent.
function refreshPicker() {
  let ids = [];
  try {
    const saved = JSON.parse(localStorage.getItem(listKey));
    if (Array.isArray(saved)) ids = saved.filter(id => typeof id === 'string' && id);
  } catch (_) {}
  const previous = localStorage.getItem(currentKey);
  for (const id of [previous, sessionId]) {
    if (id && !ids.includes(id)) ids.push(id);
  }
  localStorage.setItem(listKey, JSON.stringify(ids));
  picker.options.length = 1;
  ids.forEach((id, i) => picker.add(new Option('对话 ' + (i + 1), id)));
  picker.value = sessionId;
  sessionStorage.setItem(currentKey, sessionId);
  if (sessionId) localStorage.setItem(currentKey, sessionId);
}

function busy(value) {
  isWaiting = value;
  picker.disabled = value;
  feedback.disabled = value;
  sendBtn.disabled = value;
}

picker.addEventListener('change', () => {
  if (isWaiting) return;
  sessionId = picker.value;
  refreshPicker();
  chatArea.replaceChildren(welcome);
  welcome.style.display = '';
  loadHistory();
});
window.addEventListener('storage', event => {
  if (event.key === listKey) {
    // Read new options without changing another tab's active conversation.
    const ids = JSON.parse(event.newValue || '[]');
    if (!Array.isArray(ids)) return;
    picker.options.length = 1;
    ids.forEach((id, i) => picker.add(new Option('对话 ' + (i + 1), id)));
    picker.value = sessionId;
  }
});

// Auto-resize textarea
function autoResize(el) {
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, 120) + 'px';
}

// Enter to send, Shift+Enter for newline
function handleKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
}

// Quick action
function sendQuick(text) {
  msgInput.value = text;
  sendMessage();
}

// Show/hide welcome
function hideWelcome() {
  const w = document.getElementById('welcome');
  if (w) w.style.display = 'none';
}

// Format message content (handle line breaks)
function formatMessage(content) {
  return escapeHtml(content).replace(/\\n/g, '<br>');
}

// Add message to chat
function addMessage(role, content, time) {
  hideWelcome();
  
  const div = document.createElement('div');
  div.className = 'message ' + role;
  
  const avatar = role === 'user' ? '👤' : '🌟';
  const timeStr = time || new Date().toLocaleString('zh-CN', {year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'});
  
  div.innerHTML = `
    <div class="msg-avatar">${avatar}</div>
    <div>
      <div class="msg-bubble">${escapeHtml(content)}</div>
      <div class="msg-time">${timeStr}</div>
    </div>
  `;
  chatArea.appendChild(div);
  scrollToBottom();
  return div;
}

// Typing indicator
function showTyping() {
  const div = document.createElement('div');
  div.className = 'message assistant';
  div.id = 'typing-indicator';
  div.innerHTML = `
    <div class="msg-avatar">🌟</div>
    <div class="msg-bubble">
      <div class="typing">
        <div class="typing-dot"></div>
        <div class="typing-dot"></div>
        <div class="typing-dot"></div>
      </div>
    </div>
  `;
  chatArea.appendChild(div);
  scrollToBottom();
}

function hideTyping() {
  const t = document.getElementById('typing-indicator');
  if (t) t.remove();
}

// Send message
async function sendMessage() {
  const text = msgInput.value.trim();
  if (!text || isWaiting) return;
  
  busy(true);
  msgInput.value = '';
  autoResize(msgInput);
  
  addMessage('user', text);
  
  // 创建助手消息容器（用于流式输出）
  const assistantDiv = document.createElement('div');
  assistantDiv.className = 'message assistant';
  assistantDiv.innerHTML = `
    <div class="msg-avatar">🤖</div>
    <div class="msg-content">
      <div class="msg-bubble" id="streaming-bubble">
        <div class="typing-indicator">
          <span></span><span></span><span></span>
        </div>
      </div>
    </div>
  `;
  chatArea.appendChild(assistantDiv);
  scrollToBottom();
  
  const streamingBubble = document.getElementById('streaming-bubble');
  let fullContent = '';
  
  try {
    const resp = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: text, session_id: sessionId })
    });
    
    if (!resp.ok) throw new Error('请求失败: ' + resp.status);
    
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let pending = '';
    
    while (true) {
      const { done, value } = await reader.read();
      pending += decoder.decode(value, {stream: !done});
      const lines = pending.split(/\\r?\\n/);
      if (!done) pending = lines.pop();
      
      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const data = JSON.parse(line.slice(6));
            
            if (data.type === 'session') {
              sessionId = data.session_id;
              refreshPicker();
            } else if (data.type === 'chunk') {
              fullContent += data.content;
              streamingBubble.innerHTML = formatMessage(fullContent);
              scrollToBottom();
            } else if (data.type === 'done') {
              streamingBubble.removeAttribute('id');
            }
          } catch (e) {
            // ignore parse errors
          }
        }
      }
      if (done) break;
    }
  } catch (err) {
    streamingBubble.innerHTML = '<span style="color: #ef4444;">发送失败，请重试</span>';
    console.error(err);
  } finally {
    streamingBubble.removeAttribute('id');
    busy(false);
    msgInput.focus();
  }
}

// Load history on page load
async function loadHistory() {
  try {
    if (!sessionId) return;
    busy(true);
    const params = new URLSearchParams({limit: '200', session_id: sessionId});
    const resp = await fetch('/api/chat/history?' + params);
    if (!resp.ok) throw new Error('history');
    const data = await resp.json();
    
    if (data.messages && data.messages.length > 0) {
      hideWelcome();
      for (const msg of data.messages) {
        const time = new Date(msg.timestamp).toLocaleString('zh-CN', {year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit'});
        addMessage(msg.role, msg.content, time);
      }
    }
  } catch (e) {
    showToast('对话记录加载失败');
  } finally {
    busy(false);
  }
}

// Helpers
function scrollToBottom() {
  requestAnimationFrame(() => {
    chatArea.scrollTop = chatArea.scrollHeight;
  });
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

function showToast(msg) {
  toast.textContent = msg;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 3000);
}

// Init
refreshPicker();
msgInput.focus();
loadHistory();
</script>
</body>
</html>"""


def create_chat_router(*, auto_complete=True) -> APIRouter:
    """创建聊天 API 路由"""
    router = APIRouter(tags=["chat"])

    def account(request):
        state = request.app.state
        if not hasattr(state, "accounts"):
            return "xiaobo", _handler, _memory
        name = request.headers.get("x-xiaobai-user") if state.proxy_auth else "xiaobo"
        if name not in state.accounts:
            raise HTTPException(status_code=403, detail="Account unavailable")
        return name, *state.accounts[name]

    @router.get("/chat", response_class=HTMLResponse)
    async def chat_page(request: Request):
        """聊天页面"""
        name, _, _ = account(request)
        if name == "xiaobo":
            return CHAT_HTML
        return CHAT_HTML.replace("'xiaobo_session_", f"'{name}:xiaobo_session_")

    @router.post("/api/chat", response_model=ChatResponse)
    async def chat_send(req: ChatRequest, request: Request):
        """发送消息并获取回复（非流式，兼容旧客户端）"""
        _, handler, memory = account(request)
        if not handler:
            return {"error": "聊天模块未初始化"}, 500

        # 整个请求持有自己的会话编号，避免其他请求在 await 期间覆盖它。
        session_id = req.session_id or str(uuid.uuid4())

        # 先检测任务列表（在LLM回复前，确保任务状态已更新）
        if not hasattr(request.app.state, "accounts") and _detect_task_list and not is_control(req.message):
            await _detect_task_list(req.message)
        
        reply = await handler.handle_message(req.message, session_id=session_id)
        
        # 检测任务完成
        import logging
        if auto_complete and not is_control(req.message):
            from src.utils.task_detector import detect_task_completion_sync
            detect_task_completion_sync(req.message, handler.llm, logging.getLogger(__name__))
        
        return ChatResponse(
            reply=reply,
            session_id=session_id,
        )

    @router.post("/api/chat/stream")
    async def chat_stream(req: ChatRequest, request: Request):
        """发送消息并获取流式回复（SSE）"""
        from fastapi.responses import StreamingResponse
        
        _, handler, memory = account(request)
        if not handler:
            return {"error": "聊天模块未初始化"}, 500

        session_id = req.session_id or str(uuid.uuid4())
        
        # 先检测任务列表（在LLM回复前，确保任务状态已更新）
        if not hasattr(request.app.state, "accounts") and _detect_task_list and not is_control(req.message):
            await _detect_task_list(req.message)
        
        async def event_generator():
            """SSE 事件生成器"""
            
            # 发送 session_id
            yield f"data: {json.dumps({'type': 'session', 'session_id': session_id})}\n\n"
            
            # 流式生成回复
            async for chunk in handler.stream_handle_message(req.message, session_id=session_id):
                yield f"data: {json.dumps({'type': 'chunk', 'content': chunk})}\n\n"
            
            # 检测任务完成
            if auto_complete and not is_control(req.message):
                from src.utils.task_detector import detect_task_completion_sync
                detect_task_completion_sync(req.message, handler.llm, logging.getLogger(__name__))
            
            # 发送完成信号
            yield f"data: {json.dumps({'type': 'done'})}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @router.get("/api/chat/history")
    async def chat_history(request: Request, limit: int = 30, session_id: Optional[str] = None):
        """获取对话历史"""
        _, handler, memory = account(request)
        if not memory or not session_id:
            return {"messages": []}

        messages = await memory.get_messages(session_id=session_id, limit=max(1, min(limit, 200)))
        # get_messages 返回 DESC（最新在前），聊天界面需要 ASC（旧的在前）
        messages = list(reversed(messages))
        return {
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "timestamp": m.timestamp.isoformat(),
                    "session_id": m.session_id,
                }
                for m in messages
            ]
        }

    @router.post("/api/chat/document")
    async def add_document(request: Request, name: str):
        from src.companion.study_plus import upload
        _,_,memory=account(request)
        if request.headers.get("content-type")!="application/octet-stream":
            raise HTTPException(415)
        buf=bytearray()
        async for part in request.stream():
            if len(buf)+len(part)>900000:
                raise HTTPException(413)
            buf.extend(part)
        try:
            return {"count":await upload(memory.managed,name,bytes(buf))}
        except (ValueError,TimeoutError):
            raise HTTPException(422,detail="Unsupported or oversized document")
    return router
