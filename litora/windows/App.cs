using System;
using System.Diagnostics;
using System.IO;
using System.Drawing;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

[assembly: System.Reflection.AssemblyTitle("Litora")]
[assembly: System.Reflection.AssemblyProduct("Litora")]
[assembly: System.Reflection.AssemblyVersion("1.6.3.0")]
[assembly: System.Reflection.AssemblyFileVersion("1.6.3.0")]
[assembly: System.Reflection.AssemblyInformationalVersion("1.6.3")]

internal sealed class Litora : Form {
    readonly WebView2 web = new WebView2();
    readonly Process backend = new Process();
    readonly NotifyIcon notify = new NotifyIcon();
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly string home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Litora","Workspace");
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] static extern uint GetDpiForSystem();
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr handle,int attribute,ref int value,int bytes);
    [STAThread] static void Main(string[] args) {
        SetProcessDpiAwarenessContext(new IntPtr(-4));
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using(var mutex = new System.Threading.Mutex(false,"Local\\Litora.ResearchDesk.1")) {
            if (!mutex.WaitOne(0)) return;
            Application.Run(new Litora(args));
        }
    }
    Litora(string[] args) {
        Text="Litora"; BackColor=Color.FromArgb(10,11,17);
        if(args.Length==2 && args[0]=="--workspace") home=Path.GetFullPath(args[1]);
        Directory.CreateDirectory(home);
        StartPosition=FormStartPosition.CenterScreen;
        var bounds=Screen.PrimaryScreen.WorkingArea;
        // The WebView uses logical pixels. Match its scale on high-DPI desktops.
        double scale=GetDpiForSystem()/96.0;
        Size=new Size(Math.Min(bounds.Width,(int)Math.Round(1360*scale)),
                      Math.Min(bounds.Height,(int)Math.Round(900*scale)));
        MinimumSize=new Size(380,480);
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        string prefs=Path.Combine(home,".litora.env");
        bool en=File.Exists(prefs) && File.ReadAllText(prefs).Contains("_NATIVE_LANGUAGE='en'");
        var splash=new Label{Text=en?"Litora\r\n\r\nOpening your research desk…":"Litora\r\n\r\n正在打开研究工作台…",TextAlign=ContentAlignment.MiddleCenter,
            Dock=DockStyle.Fill,ForeColor=Color.White,Font=new Font("Microsoft YaHei UI",14)};
        Controls.Add(splash);
        int dark=1; DwmSetWindowAttribute(Handle,20,ref dark,4);
        notify.Text="Litora";notify.Icon=Icon;
        notify.BalloonTipClicked+=(s,e)=>{WindowState=FormWindowState.Normal;Activate();notify.Visible=false;};
        Action<string> log = text => File.AppendAllText(Path.Combine(home,"window.log"),DateTime.Now.ToString("T")+" "+text+Environment.NewLine);
        Shown+=async(s,e)=>{
            try {
                backend.StartInfo=new ProcessStartInfo(Path.Combine(root,"runtime","python.exe"),"-B -u -m litora.server --desktop"){
                    CreateNoWindow=true,WorkingDirectory=root,UseShellExecute=false,
                    RedirectStandardOutput=true, RedirectStandardInput=true,RedirectStandardError=true};
                var env=backend.StartInfo.EnvironmentVariables;
                env["PYTHONUTF8"]="1";env["LITORA_HOME"]=home;env["LITORA_DATA_DIR"]=Path.Combine(home,"data");
                backend.ErrorDataReceived+=(a,b)=>{if(b.Data!=null)try{File.AppendAllText(Path.Combine(home,"startup.log"),b.Data+Environment.NewLine);}catch(IOException){}};
                env["LITORA_PARENT"]=Process.GetCurrentProcess().Id.ToString();
                string channel="Litora-"+Guid.NewGuid().ToString("N");
                env["LITORA_CHANNEL"]=channel;
                var handshake=ReadEndpoint(channel);
                backend.Start();backend.BeginErrorReadLine();DrainOutput();
                web.Dock=DockStyle.Fill;web.DefaultBackgroundColor=BackColor;
                Controls.Add(web);
                var options=new CoreWebView2EnvironmentOptions();
                if(!File.Exists(Path.Combine(home,"hardware-acceleration")))
                    options.AdditionalBrowserArguments="--disable-gpu --disable-gpu-compositing";
                var environment=await CoreWebView2Environment.CreateAsync(null,Path.Combine(home,"WebView2"),options);
                await web.EnsureCoreWebView2Async(environment);
                if(await Task.WhenAny(handshake,Task.Delay(60000))!=handshake)
                    throw new TimeoutException(en?"Local service did not start in time.":"本地服务启动超时。");
                string url=(await handshake ?? "").Trim();
                Uri endpoint;
                if(!Uri.TryCreate(url,UriKind.Absolute,out endpoint) || endpoint.Scheme!="http" ||
                   endpoint.Host!="127.0.0.1" || endpoint.UserInfo!="" || endpoint.Fragment.Length<32)
                    throw new Exception((en?"Local service failed. See ":"本地服务无法启动，请查看 ")+Path.Combine(home,"startup.log"));
                var api=web.CoreWebView2;
                api.Settings.AreDevToolsEnabled=false;
                api.Settings.AreDefaultContextMenusEnabled=false;
                api.Settings.IsStatusBarEnabled=false;
                api.NewWindowRequested+=(a,b)=>{b.Handled=true;External(b.Uri);};
                var origin=new Uri(url).GetLeftPart(UriPartial.Authority)+"/";
                api.NavigationStarting+=(a,b)=>{if(!b.Uri.StartsWith(origin)){b.Cancel=true;External(b.Uri);}};
                api.WebMessageReceived+=(a,b)=>{
                    string text=b.TryGetWebMessageAsString();
                    if(WindowState==FormWindowState.Minimized&&text.StartsWith("answer:")&&text.Length>7){
                        notify.Visible=true;notify.ShowBalloonTip(5000,"Litora",text.Substring(7),ToolTipIcon.Info);
                    }
                };
                api.NavigationCompleted+=(a,b)=>{if(b.IsSuccess){splash.Visible=false;web.BringToFront();}};
                Resize+=(a,b)=>{if(WindowState!=FormWindowState.Minimized)notify.Visible=false;};
                api.Navigate(url);
            }catch(Exception ex){
                log(ex.GetType().Name+" "+ex.Message);
                splash.Text="Litora\r\n\r\n"+ex.Message;
                if(ex is WebView2RuntimeNotFoundException && MessageBox.Show(en?"Microsoft Edge WebView2 is required. Open its download page?":"需要 Microsoft Edge WebView2 运行时。打开官方下载页？","Litora",MessageBoxButtons.YesNo)==DialogResult.Yes)
                    External("https://developer.microsoft.com/microsoft-edge/webview2/");
            }
        };
        FormClosed+=(s,e)=>{
            notify.Dispose();web.Dispose();
            try{backend.StandardInput.Close();}catch(InvalidOperationException){}
            backend.Dispose();
        };
    }
    static async Task<string> ReadEndpoint(string channel) {
        var security=new System.IO.Pipes.PipeSecurity();
        using(var current=System.Security.Principal.WindowsIdentity.GetCurrent()) {
            security.AddAccessRule(new System.IO.Pipes.PipeAccessRule(
                current.User,System.IO.Pipes.PipeAccessRights.FullControl,
                System.Security.AccessControl.AccessControlType.Allow));
        }
        using(var pipe=new System.IO.Pipes.NamedPipeServerStream(channel,System.IO.Pipes.PipeDirection.In,1,
                System.IO.Pipes.PipeTransmissionMode.Byte,System.IO.Pipes.PipeOptions.Asynchronous,0,0,security)) {
            await Task.Factory.FromAsync(pipe.BeginWaitForConnection,pipe.EndWaitForConnection,null);
            using(var reader=new StreamReader(pipe)) return await reader.ReadLineAsync();
        }
    }
    async void DrainOutput(){
        try {while(await backend.StandardOutput.ReadLineAsync()!=null){}}catch(ObjectDisposedException){}catch(IOException){}
    }
    static void External(string value){
        Uri uri;
        if(Uri.TryCreate(value,UriKind.Absolute,out uri)&&(uri.Scheme=="https"||uri.Scheme=="http"))
            Process.Start(new ProcessStartInfo(uri.AbsoluteUri){UseShellExecute=true});
    }
}
