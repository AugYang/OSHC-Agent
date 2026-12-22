using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

class DesktopApp : Form {
    const string Home = "http://127.0.0.1:8501/";
    readonly bool check;
    readonly string root = File.ReadAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "project.txt")).Trim();
    readonly Label status = new Label { Dock = DockStyle.Fill, TextAlign = ContentAlignment.MiddleCenter,
        ForeColor = Color.FromArgb(10,85,93), Font = new Font("Microsoft YaHei UI", 13) };
    readonly WebView2 web = new WebView2 {Dock = DockStyle.Fill};
    static readonly string dockerDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Programs\DockerDesktop");
    static readonly string docker = Path.Combine(dockerDir, @"resources\bin\docker.exe");

    [STAThread]
    static int Main(string[] args) {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new DesktopApp(Array.IndexOf(args,"--check") >= 0));
        return Environment.ExitCode;
    }
    DesktopApp(bool test) {
        check = test;
        if (check) { Opacity = 0; ShowInTaskbar = false; Environment.ExitCode = 1; }
        Text = "OSHC Agent  ·  医疗保险与预约助手";
        StartPosition = FormStartPosition.CenterScreen;
        Size = new Size(1140,820);
        MinimumSize = new Size(640,480);
        BackColor = Color.White;
        Controls.Add(status);
        Shown += Start;
    }
    bool RunDocker(string args, int seconds) {
        var info = new ProcessStartInfo(docker,args) {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true
        };
        using (Process p = Process.Start(info)) {
            p.BeginOutputReadLine();
            p.BeginErrorReadLine();
            if (p.WaitForExit(seconds*1000)) return p.ExitCode == 0;
            p.Kill();
            return false;
        }
    }
    void Boot() {
        if (!File.Exists(Path.Combine(root,"backend",".env")) || !File.Exists(Path.Combine(root,".env")))
            throw new Exception("无法读取 WSL 项目或环境文件，请检查 Ubuntu-24.04 和 Agent 目录。");
        if (!RunDocker("info --format {{.ServerVersion}}", 10)) {
            Process.Start(Path.Combine(dockerDir,"Docker Desktop.exe"));
            int i = 0;
            while (!RunDocker("info --format {{.ServerVersion}}", 6)) {
                if (++i > 45) throw new Exception("Docker Desktop 未就绪，请启动后重试。");
                Thread.Sleep(2000);
            }
        }
        if (!RunDocker("compose --env-file .env --env-file backend/.env -f compose.yaml up -d --wait --wait-timeout 180", 420))
            throw new Exception("服务未就绪，请在 Docker Desktop 检查 oshc-backend 容器。");
        foreach (string url in new [] { "http://127.0.0.1:8000/api/health/", Home + "_stcore/health" }) {
            var req = WebRequest.CreateHttp(url);
            req.Proxy = null;
            req.Timeout = 6000;
            using (var res = (HttpWebResponse)req.GetResponse())
                if (res.StatusCode != HttpStatusCode.OK) throw new Exception("健康检查失败。");
        }
    }
    async void Start(object sender, EventArgs ev) {
        try {
            status.Text = "OSHC Agent\n\n正在启动 Docker 和本地医疗助手，请稍候…";
            await Task.Run((Action)Boot);
            if (IsDisposed) return;
            status.Text = "正在加载助手…";
            Controls.Add(web);
            var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Profile"));
            await web.EnsureCoreWebView2Async(env);
            var core = web.CoreWebView2;
            core.NavigationStarting += (s,e) => { if (!e.Uri.StartsWith(Home,StringComparison.OrdinalIgnoreCase)) e.Cancel = true; };
            core.NewWindowRequested += (s,e) => { e.Handled = true; };
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            web.BringToFront();
            core.Navigate(Home);
            for (int i=0; i<90; i++) {
                await Task.Delay(500);
                if (IsDisposed) return;
                string ready = await core.ExecuteScriptAsync("document.body.innerText.includes('Independent OSHC Agent Prototype') && !!document.querySelector('input[type=password],textarea')");
                if (ready == "true") {
                    if (check) { Environment.ExitCode = 0; Close(); }
                    return;
                }
            }
            throw new Exception("助手页面加载超时，请重试。");
        } catch(Exception ex) {
            if (IsDisposed) return;
            if (check) { File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"check-error.txt"), ex.Message); Close(); }
            else { status.Text = "启动失败\n\n" + ex.Message; status.BringToFront(); }
        }
    }
}
