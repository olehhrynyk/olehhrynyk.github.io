"""Shared stylesheet for the generated pages (Tech Inbox, Skill Shelf). Matches the homepage tokens."""

CSS = """
  :root {
    --bg:#0b0d10; --bg-elev:#111418; --bg-card:#0f1216; --border:#20262d; --border-soft:#161a1f;
    --fg:#e6e8ec; --fg-2:#b6bcc6; --fg-3:#8b949e; --fg-4:#768089;
    --accent:#b6f36a; --cyan:#79c0ff; --link:#cdeeff;
    --mono:"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    --sans:"Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
    --radius:14px;
  }
  * { box-sizing:border-box; }
  html { background:var(--bg); }
  body {
    margin:0; color:var(--fg); font-family:var(--sans); font-size:16px; line-height:1.55;
    background:
      radial-gradient(900px 500px at 85% -10%, rgba(182,243,106,0.05), transparent 60%),
      radial-gradient(700px 400px at 0% 100%, rgba(121,192,255,0.04), transparent 60%),
      var(--bg);
    -webkit-font-smoothing:antialiased;
  }
  a { color:var(--link); text-decoration:none; }
  a:hover { color:#fff; }
  ::selection { background:rgba(182,243,106,0.25); color:#fff; }
  .wrap { max-width:880px; margin:0 auto; padding:0 24px; }
  .mono { font-family:var(--mono); }

  .nav { position:sticky; top:0; z-index:30; background:rgba(11,13,16,0.78);
    backdrop-filter:saturate(140%) blur(10px); -webkit-backdrop-filter:saturate(140%) blur(10px);
    border-bottom:1px solid var(--border-soft); }
  .nav-row { display:flex; align-items:center; gap:18px; padding:14px 24px; font-family:var(--mono); font-size:13px; max-width:880px; margin:0 auto; }
  .brand { color:var(--fg); font-weight:500; white-space:nowrap; }
  .brand .tilde { color:var(--accent); }
  .brand .slash { color:var(--fg-4); }
  .brand .here { color:var(--fg-2); }
  .nav-links { display:flex; gap:4px; margin-left:auto; flex-wrap:wrap; }
  .nav-links a { color:var(--fg-2); padding:6px 10px; border-radius:8px; border:1px solid transparent; white-space:nowrap; }
  .nav-links a:hover { color:#fff; background:var(--bg-elev); border-color:var(--border); }
  .nav-links .dollar { color:var(--accent); margin-right:4px; }
  .nav-links a.cta { color:#0b0d10; background:var(--accent); border-color:var(--accent); font-weight:600; }
  .nav-links a.cta:hover { background:#c5fa78; }

  header.top { padding:56px 0 8px; }
  .label { font-family:var(--mono); font-size:12px; color:var(--fg-3); margin-bottom:14px; display:inline-flex; align-items:center; gap:8px; }
  .label::before { content:""; width:6px; height:6px; border-radius:50%; background:var(--accent); box-shadow:0 0 0 4px rgba(182,243,106,0.12); }
  h1, h2, h3 { margin:0; letter-spacing:-0.02em; }
  h1 { font-size:clamp(36px, 6vw, 60px); line-height:1.05; font-weight:700; }
  .gt { color:var(--fg-3); font-weight:400; margin-right:10px; }
  .gt::before { content:attr(data-p); }
  p { color:var(--fg-2); margin:0 0 14px; }
  .lead { font-size:18px; max-width:62ch; margin-top:18px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:22px; }
  .chip { display:inline-flex; align-items:center; gap:6px; padding:4px 10px; border:1px solid var(--border);
    border-radius:999px; background:var(--bg-elev); font-family:var(--mono); font-size:12px; color:var(--fg-2); }
  .chip .k { color:var(--fg-4); }

  .file { border:1px solid var(--border); border-radius:var(--radius); background:var(--bg-card); overflow:hidden; }
  .file-head { display:flex; align-items:center; gap:10px; padding:10px 14px; border-bottom:1px solid var(--border);
    background:linear-gradient(180deg, #14181d 0%, #0f1216 100%); font-family:var(--mono); font-size:12px; color:var(--fg-3); }
  .lights { display:inline-flex; gap:6px; margin-right:4px; }
  .light { width:10px; height:10px; border-radius:50%; }
  .light.r { background:#ff5f57; } .light.y { background:#febc2e; } .light.g { background:#28c840; }
  .file-head .name { color:var(--fg-2); }
  .file-head .name .ext { color:var(--accent); }
  .file-head .badge { margin-left:auto; color:var(--fg-4); font-size:11px; }
  .file-body { padding:22px; }

  section { padding:28px 0; }
  .take p { font-size:17px; color:var(--fg); margin:0; max-width:68ch; }
  .take .sig { font-family:var(--mono); font-size:12px; color:var(--fg-4); margin-top:12px; }

  .picks { display:flex; flex-direction:column; gap:16px; }
  .pick { display:grid; grid-template-columns:56px 1fr; gap:4px 18px; padding:24px; border:1px solid var(--border);
    border-radius:var(--radius); background:var(--bg-card); }
  .pick .rank { font-family:var(--mono); font-size:28px; font-weight:600; color:var(--accent); line-height:1; padding-top:4px; }
  .pick .tags { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:10px; }
  .tag { font-family:var(--mono); font-size:11px; color:var(--fg-3); padding:2px 8px; border:1px solid var(--border);
    border-radius:999px; background:var(--bg-elev); }
  .tag.cat { color:var(--cyan); border-color:rgba(121,192,255,0.35); }
  .tag.v { color:#0b0d10; background:var(--accent); border-color:var(--accent); font-weight:600; text-transform:uppercase; letter-spacing:.05em; }
  .pick h2 { font-size:clamp(20px, 2.6vw, 24px); line-height:1.25; font-weight:700; }
  .pick h2 a { color:#fff; }
  .pick h2 a:hover { color:var(--accent); }
  .pick h2 .ext { color:var(--fg-4); font-weight:400; font-size:.8em; margin-left:6px; }
  .pick .src { font-family:var(--mono); font-size:12px; color:var(--fg-3); margin:6px 0 14px; display:flex; flex-wrap:wrap; gap:4px 12px; }
  .pick .src .s + .s::before { content:"·"; color:var(--fg-4); margin-right:12px; }
  .pick dl { margin:0; display:grid; grid-template-columns:110px 1fr; gap:10px 16px; }
  .pick dt { font-family:var(--mono); font-size:12px; color:var(--cyan); padding-top:3px; }
  .pick dt::after { content:":"; color:var(--fg-4); }
  .pick dd { margin:0; color:var(--fg-2); font-size:15px; }
  .pick .also { grid-column:2; font-family:var(--mono); font-size:12px; margin-top:14px; display:flex; flex-wrap:wrap; gap:6px 14px; }
  .pick .also a { color:var(--fg-3); }
  .pick .also a:hover { color:var(--fg); }
  .pick .body { min-width:0; }

  .legend { font-family:var(--mono); font-size:12px; color:var(--fg-3); display:flex; flex-wrap:wrap; gap:6px 18px; margin-top:16px; }
  .legend b { color:var(--accent); font-weight:600; text-transform:uppercase; letter-spacing:.05em; }

  h3.sec { font-family:var(--mono); font-size:13px; font-weight:500; color:var(--fg-2); margin-bottom:14px; letter-spacing:0; }
  h3.sec .dollar { color:var(--accent); margin-right:6px; }
  .steps { margin:0; padding:0; list-style:none; counter-reset:s; display:flex; flex-direction:column; gap:10px; }
  .steps li { counter-increment:s; display:grid; grid-template-columns:28px 1fr; gap:10px; color:var(--fg-2); font-size:15px; }
  .steps li::before { content:counter(s, decimal-leading-zero); font-family:var(--mono); font-size:12px; color:var(--accent); padding-top:3px; }
  .steps b { color:var(--fg); font-weight:600; }
  .note { font-family:var(--mono); font-size:12px; color:var(--fg-4); margin:16px 0 0; }

  .archive { list-style:none; margin:0; padding:0; }
  .archive li { display:grid; grid-template-columns:150px 1fr; gap:16px; padding:12px 0; border-bottom:1px dashed var(--border); }
  .archive li:last-child { border-bottom:0; }
  .archive .d { font-family:var(--mono); font-size:13px; color:var(--accent); }
  .archive .d span { color:var(--fg-4); margin-right:8px; }
  .archive .t { color:var(--fg-2); font-size:14px; }
  .archive a:hover .t { color:#fff; }
  .archive .current .d::after { content:" ← you are here"; color:var(--fg-4); }

  .empty { text-align:center; padding:48px 22px; color:var(--fg-3); font-family:var(--mono); font-size:14px; }

  footer { padding:32px 0 48px; border-top:1px solid var(--border-soft); margin-top:28px; font-family:var(--mono); font-size:12px; color:var(--fg-4); }
  footer .row { display:flex; justify-content:space-between; flex-wrap:wrap; gap:12px; }
  footer a { color:var(--fg-3); }
  footer a:hover { color:var(--fg); }

  @media (max-width:640px) {
    .nav-links a:not(.cta) { display:none; }
    header.top { padding-top:36px; }
    .pick { grid-template-columns:1fr; padding:20px; }
    .pick .rank { font-size:22px; }
    .pick dl { grid-template-columns:1fr; gap:2px; }
    .pick dd { margin-bottom:10px; }
    .pick .also { grid-column:1; }
    .archive li { grid-template-columns:1fr; gap:2px; }
    .file-body { padding:18px; }
  }
"""
