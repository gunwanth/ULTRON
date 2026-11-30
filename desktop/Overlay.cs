using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using Microsoft.Win32;

public class Overlay : Window {
    readonly Button mic = new Button();
    readonly ComboBox voicePicker = new ComboBox { Margin = new Thickness(0, 0, 0, 4), ToolTip = "Select voice recognition engine (Google Voice Picker)" };
    readonly TextBox command = new TextBox();
    readonly TextBlock output = new TextBlock { TextWrapping = TextWrapping.Wrap };
    readonly Button approve = new Button { Content = "Approve and send", Visibility = Visibility.Collapsed };
    readonly StackPanel details = new StackPanel();
    readonly DispatcherTimer idle = new DispatcherTimer { Interval = TimeSpan.FromMinutes(2) };
    SpeechRecognitionEngine engine;
    Microphone recorder;
    readonly System.Windows.Forms.NotifyIcon tray = new System.Windows.Forms.NotifyIcon();
    readonly List<System.Windows.Forms.ToolStripMenuItem> voiceMenuItems = new List<System.Windows.Forms.ToolStripMenuItem>();
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr h,int id,uint mods,uint key);
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool UnregisterHotKey(IntPtr h,int id);
    readonly SpeechSynthesizer voice = new SpeechSynthesizer();
    bool listening, busy, speaking;
    int session;
    string pending;
    string previousTask;
    string speechMode = "windows";
    int revision;
    readonly string endpoint = Environment.GetEnvironmentVariable("ULTRON_GATEWAY") ?? "http://127.0.0.1:8642";
    readonly string token = Environment.GetEnvironmentVariable("ULTRON_TOKEN");

    public Overlay() {
        Title = "ULTRON"; Topmost = true; Width = 192; SizeToContent = SizeToContent.Height;
        WindowStyle = WindowStyle.ToolWindow; ResizeMode = ResizeMode.NoResize;
        Left = SystemParameters.WorkArea.Right - 215; Top = SystemParameters.WorkArea.Bottom - 180;
        var layout = new StackPanel { Margin = new Thickness(7) };
        Content = layout; mic.Content = "Mic off"; mic.Height = 40; layout.Children.Add(mic);
        mic.Click += delegate { if (listening || speaking) Stop(); else Start(); };
        mic.MouseRightButtonUp += delegate { Panel(details.Visibility != Visibility.Visible); };
        details.Visibility = Visibility.Collapsed; layout.Children.Add(details);
        var voiceOptions = new[] {
            new[] { "Google Voice (en-US)", "google:en-US" },
            new[] { "Google Voice (en-IN)", "google:en-IN" },
            new[] { "Google Voice (en-GB)", "google:en-GB" },
            new[] { "Windows Speech (Offline)", "windows" },
            new[] { "Whisper (Local)", "whisper" }
        };
        foreach (var opt in voiceOptions) {
            voicePicker.Items.Add(new ComboBoxItem { Content = opt[0], Tag = opt[1] });
        }
        bool hasWhisper = !String.IsNullOrEmpty(Environment.GetEnvironmentVariable("ULTRON_WHISPER_URL"));
        bool hasGoogle = !String.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("ULTRON_GOOGLE_SPEECH_KEY"));
        voicePicker.SelectedIndex = hasWhisper ? 4 : hasGoogle ? 0 : 3;
        speechMode = voiceOptions[voicePicker.SelectedIndex][1];
        mic.ToolTip = "Toggle microphone (" + speechMode + "). Right-click for commands and details.";
        voicePicker.SelectionChanged += delegate {
            var item = voicePicker.SelectedItem as ComboBoxItem;
            if (item != null) SetSpeechMode(Convert.ToString(item.Tag));
        };
        details.Children.Add(voicePicker);
        details.Children.Add(command);
        details.Children.Add(new ScrollViewer { Content=output, MaxHeight=320, VerticalScrollBarVisibility=ScrollBarVisibility.Auto });
        details.Children.Add(approve);
        var dismiss = new Button { Content = "Dismiss" };
        details.Children.Add(dismiss);
        dismiss.Click += async delegate {
            if(busy)return;
            if(pending!=null){try { await Post("/v2/tasks/"+pending+"/cancel",new {}); } catch(Exception ex){output.Text=ex.Message;}}
            pending=null; approve.Visibility=Visibility.Collapsed; Panel(false);
        };
        tray.Icon = System.Drawing.SystemIcons.Application; tray.Text="ULTRON"; tray.Visible=true;
        var menu = new System.Windows.Forms.ContextMenuStrip();
        menu.Items.Add("Commands",null,delegate { Show(); Panel(true); Activate(); command.Focus(); });
        var voiceMenu = new System.Windows.Forms.ToolStripMenuItem("Voice Picker");
        foreach (var opt in new[] {
            new[] { "Google Voice (en-US)", "google:en-US" },
            new[] { "Google Voice (en-IN)", "google:en-IN" },
            new[] { "Google Voice (en-GB)", "google:en-GB" },
            new[] { "Windows Speech (Offline)", "windows" }
        }) {
            string mode = opt[1];
            var mi = new System.Windows.Forms.ToolStripMenuItem(opt[0]) { Tag = mode, Checked = (speechMode == mode) };
            mi.Click += delegate { SetSpeechMode(mode); };
            voiceMenuItems.Add(mi);
            voiceMenu.DropDownItems.Add(mi);
        }
        menu.Items.Add(voiceMenu);
        menu.Items.Add("Test speaker",null,delegate {
            if (busy || speaking) return;
            Show(); Panel(true); Release(); idle.Stop();
            SpeakReply("Ultron speaker test.");
        });
        menu.Items.Add("Mic off",null,delegate { Stop(); });
        menu.Items.Add("Exit",null,delegate { Close(); }); tray.ContextMenuStrip=menu;
        SourceInitialized += delegate {
            var h=new System.Windows.Interop.WindowInteropHelper(this).Handle;
            System.Windows.Interop.HwndSource.FromHwnd(h).AddHook(delegate(IntPtr hwnd,int msg,IntPtr w,IntPtr l,ref bool handled){
                if(msg==0x0312 && w.ToInt32()==1){if(listening || speaking)Stop();else Start();handled=true;} return IntPtr.Zero;
            });
            RegisterHotKey(h,1,0x4003,0x55);
        };
        command.ToolTip = "Type a command and press Enter";
        command.KeyDown += async delegate(object s, KeyEventArgs e) {
            if (e.Key == Key.Enter && !busy && !speaking && pending == null) {
                string value = command.Text; command.Clear(); await Submit(value, false);
            }
        };
        approve.Click += async delegate { if (pending != null && !busy) await Submit("", true); };
        idle.Tick += delegate { Stop(); };
        SystemEvents.SessionSwitch += SessionChanged;
        Closed += delegate { SystemEvents.SessionSwitch -= SessionChanged; Stop(); tray.Dispose(); voice.Dispose(); };
        voice.SpeakCompleted += delegate(object sender, SpeakCompletedEventArgs e) { Dispatcher.BeginInvoke(new Action(async delegate {
            if (e.Error != null) { Panel(true); output.Text = "Speech playback failed: " + e.Error.Message; }
            speaking = false; Label();
            await Task.Delay(450);
            if (listening && !busy && !speaking && pending == null) Capture();
            Label();
        })); };
        PreviewKeyDown += delegate(object s, KeyEventArgs e) { if (e.Key == Key.Escape) Stop(); };
    }
    void Panel(bool show) {
        details.Visibility = show ? Visibility.Visible : Visibility.Collapsed;
        Width = show ? 360 : 192;
        Left = Math.Min(Left, SystemParameters.WorkArea.Right - Width);
        UpdateLayout();
        Top = Math.Max(SystemParameters.WorkArea.Top, Math.Min(Top, SystemParameters.WorkArea.Bottom - ActualHeight));
    }
    void Label() { mic.Content = speaking ? "Speaking" : busy ? "Working" : listening ? "Listening" : "Mic off"; }
    void SpeakReply(string text) {
        try {
            voice.SetOutputToDefaultAudioDevice();
            speaking = true; Label();
            voice.SpeakAsync(text.Substring(0, Math.Min(text.Length, 900)));
        } catch (Exception ex) {
            speaking = false; Panel(true); output.Text = text + "\nSpeech playback failed: " + ex.Message;
            if (listening && !busy) Capture(); Label();
        }
    }
    void SessionChanged(object s, SessionSwitchEventArgs e) {
        if (e.Reason == SessionSwitchReason.SessionLock) Dispatcher.Invoke(new Action(Stop));
    }
    void SetSpeechMode(string mode) {
        if (String.IsNullOrEmpty(mode) || speechMode == mode) return;
        speechMode = mode;
        foreach (ComboBoxItem item in voicePicker.Items) {
            if (Convert.ToString(item.Tag) == mode && voicePicker.SelectedItem != item) {
                voicePicker.SelectedItem = item;
                break;
            }
        }
        foreach (var mi in voiceMenuItems) {
            mi.Checked = (Convert.ToString(mi.Tag) == mode);
        }
        mic.ToolTip = "Toggle microphone (" + mode + "). Right-click for commands and details.";
        if (listening && !busy && !speaking && pending == null) {
            Release();
            Capture();
        }
    }
    void Capture() {
        if (engine != null || recorder != null || !listening) return;
        try {
            if (speechMode == "whisper") {
                string whisper = Environment.GetEnvironmentVariable("ULTRON_WHISPER_URL");
                if (String.IsNullOrEmpty(whisper)) {
                    Stop(); Panel(true);
                    output.Text = "ULTRON_WHISPER_URL is not configured. Select Google Voice or Windows Speech.";
                    return;
                }
                recorder = new Microphone();
                recorder.Utterance += async delegate(byte[] pcm) {
                    var stamp = session; Release(); idle.Stop(); busy = true; Label();
                    try {
                        string text = await Microphone.Transcribe(whisper, pcm);
                        busy = false;
                        if (listening && session == stamp && !String.IsNullOrWhiteSpace(text)) {
                            if (IsNoiseOrFragment(text)) {
                                output.Text = "Ignored noise/fragment: \"" + text + "\"";
                            } else {
                                await Submit(text, false);
                            }
                        }
                    } catch (Exception ex) { Stop(); Panel(true); output.Text = ex.Message; }
                    finally { busy = false; if (listening && !speaking && pending == null) Capture(); Label(); }
                };
                idle.Stop(); idle.Start(); return;
            }
            if (speechMode.StartsWith("google:")) {
                string lang = speechMode.Substring(7);
                recorder = new Microphone();
                recorder.Utterance += async delegate(byte[] pcm) {
                    var stamp = session; Release(); idle.Stop(); busy = true; Label();
                    try {
                        string text = await Microphone.TranscribeGoogle(pcm, lang);
                        busy = false;
                        if (listening && session == stamp && !String.IsNullOrWhiteSpace(text)) {
                            if (IsNoiseOrFragment(text)) {
                                output.Text = "Ignored noise/fragment: \"" + text + "\"";
                            } else {
                                await Submit(text, false);
                            }
                        }
                    } catch (Exception ex) { Stop(); Panel(true); output.Text = "Google Voice error: " + ex.Message; }
                    finally { busy = false; if (listening && !speaking && pending == null) Capture(); Label(); }
                };
                idle.Stop(); idle.Start(); return;
            }
            var current = new SpeechRecognitionEngine();
            engine = current;
            current.LoadGrammar(new DictationGrammar());
            if (current.RecognizerInfo.Culture.TwoLetterISOLanguageName == "en")
                current.LoadGrammar(ControlGrammar(current.RecognizerInfo.Culture));
            current.SetInputToDefaultAudioDevice();
            current.SpeechRecognized += delegate(object sender, SpeechRecognizedEventArgs e) {
                if (e.Result.Confidence < 0.45) { RetrySpeech(sender, e.Result.Text); return; }
                var text = e.Result.Text;
                Dispatcher.BeginInvoke(new Action(async delegate {
                    if (engine == sender && listening && !busy && pending == null) await Submit(text, false);
                }));
            };
            current.SpeechRecognitionRejected += delegate(object sender, SpeechRecognitionRejectedEventArgs e) {
                RetrySpeech(sender, e.Result == null ? "" : e.Result.Text);
            };
            current.RecognizeAsync(RecognizeMode.Multiple);
            idle.Stop(); idle.Start();
        } catch { Stop(); Panel(true); output.Text = "Microphone or English speech recognition unavailable. Type a command."; }
    }
    static readonly string[] controls = {
        "time", "date", "what time is it", "what is the time", "what is the date",
        "open calculator", "open notepad", "speak slower", "speak faster", "speak softer", "speak louder"
    };
    public static Grammar ControlGrammar(System.Globalization.CultureInfo culture) {
        var phrases = new GrammarBuilder { Culture = culture };
        phrases.Append(new Choices("Ultron", "hey Ultron"), 0, 1);
        phrases.Append("please", 0, 1);
        phrases.Append(new Choices(controls));
        phrases.Append("please", 0, 1);
        return new Grammar(phrases) { Name = "Desktop controls", Priority = 1 };
    }
    public static string ControlText(string text) {
        // Strip only a leading form of address. Preserve case, spacing and punctuation in payloads.
        string body = Regex.Replace(text, @"^\s*(?:hey\s+)?ultron(?:\s*[,!:]\s*|\s+)(?=\S)", "",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
        string plain = Regex.Replace(body.ToLowerInvariant().Replace('’', '\''), @"[.,!?\s]+", " ").Trim();
        plain = Regex.Replace(plain, @"^please | please$", "").Replace("what's ", "what is ");
        return Array.IndexOf(controls, plain) >= 0 ? plain : body;
    }
    static readonly HashSet<string> allowedSingleWords = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "time", "date", "ultron", "calendar", "inbox", "status", "help", "clock"
    };
    static readonly HashSet<string> fillerWords = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
        "uh", "um", "hmm", "ah", "oh", "eh", "huh", "okay", "ok", "yeah", "yep", "no", "the", "a", "an", "and", "so", "hey", "hi", "hello"
    };
    public static bool IsNoiseOrFragment(string raw) {
        if (String.IsNullOrWhiteSpace(raw)) return true;
        string cleaned = ControlText(raw).Trim();
        if (cleaned.Length < 2) return true;
        string plain = Regex.Replace(cleaned, @"[^\w\s]", "").Trim();
        if (plain.Length == 0 || fillerWords.Contains(plain)) return true;
        if (!plain.Contains(" ") && !allowedSingleWords.Contains(plain)) return true;
        return false;
    }
    void RetrySpeech(object sender, string candidate) {
        Dispatcher.BeginInvoke(new Action(delegate {
            if (engine == sender && listening && !busy) {
                Panel(true);
                string language = engine.RecognizerInfo.Culture.Name;
                if (!String.IsNullOrWhiteSpace(candidate) && String.IsNullOrEmpty(command.Text)) {
                    Stop();
                    command.Text = candidate;
                    command.Focus(); command.SelectAll();
                    output.Text = "Uncertain transcription (" + language + "). Edit it and press Enter, or clear it and try the mic again.";
                } else {
                    output.Text = "No confident match (" + language + "). Try again or type your command and press Enter.";
                }
            }
        }));
    }
    void Release() { if(recorder!=null){recorder.Dispose();recorder=null;} var old = engine; engine = null; if (old != null) old.Dispose(); }
    void Start() { if (busy || pending != null) return; listening = true; Capture(); Label(); }
    void Stop() { session++; previousTask=null; listening = false; speaking = false; idle.Stop(); Release(); voice.SpeakAsyncCancelAll(); Label(); }

    async Task<Dictionary<string,object>> Post(string path, object body) {
        var uri = new Uri(endpoint + path);
        if (uri.Scheme != "https" && !uri.IsLoopback) throw new InvalidOperationException("Hosted gateway requires HTTPS.");
        var req = (HttpWebRequest)WebRequest.Create(uri); req.Method = "POST";
        req.Timeout = 240000; req.ReadWriteTimeout = 240000;
        req.AllowAutoRedirect = false; req.ContentType = "application/json"; req.Headers["Authorization"] = "Bearer " + token;
        var codec = new JavaScriptSerializer();
        var bytes = Encoding.UTF8.GetBytes(codec.Serialize(body));
        using (var stream = await req.GetRequestStreamAsync()) await stream.WriteAsync(bytes,0,bytes.Length);
        using (var resp = await req.GetResponseAsync())
        using (var stream = new StreamReader(resp.GetResponseStream()))
            return codec.Deserialize<Dictionary<string,object>>(await stream.ReadToEndAsync());
    }
    public static string DesktopCommand(string text, Func<string,bool> confirm) {
        string command = text.Trim();
        bool list = Regex.IsMatch(command, @"^(?:list|show) (?:installed |my )?apps[.!?]?$", RegexOptions.IgnoreCase);
        var match = Regex.Match(command, @"^(?:please\s+)?(?:open|launch|visit)\s+(.+)$", RegexOptions.IgnoreCase);
        if (!list && !match.Success) return null;
        string target = match.Groups[1].Value.Trim();
        bool website = target.StartsWith("website ", StringComparison.OrdinalIgnoreCase) ||
            command.StartsWith("visit ", StringComparison.OrdinalIgnoreCase);
        target = Regex.Replace(target, @"^(?:website|app)\s+", "", RegexOptions.IgnoreCase);
        if (website || Regex.IsMatch(target, @"^(?:\w[\w+.-]*:|(?:[\w-]+\.)+[\w-]+(?:[/?#]|$))")) {
            Uri uri;
            string address = target.Contains("://") ? target : "https://" + target;
            if (!Uri.TryCreate(address, UriKind.Absolute, out uri) || uri.Scheme != "https" ||
                uri.HostNameType != UriHostNameType.Dns || !uri.Host.Contains(".") ||
                uri.UserInfo.Length != 0 || Regex.IsMatch(target, @"[\s\\\p{C}]"))
                return "Enter an HTTPS website address, for example https://github.com.";
            if (!confirm(uri.AbsoluteUri)) return "Website launch cancelled.";
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(uri.AbsoluteUri) { UseShellExecute = true });
            return "Requested " + uri.IdnHost + " in your default browser.";
        }
        if (Regex.IsMatch(target, @"^(?:this pc|my pc|file explorer)$", RegexOptions.IgnoreCase)) {
            if (!confirm("This PC in File Explorer")) return "File Explorer launch cancelled.";
            System.Diagnostics.Process.Start(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe"), "shell:MyComputerFolder");
            return "Opened This PC in File Explorer.";
        }
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application", true));
        dynamic folder = shell.NameSpace("shell:AppsFolder");
        var names = new List<string>();
        var matches = new List<object>();
        foreach (dynamic item in folder.Items()) {
            string name = item.Name;
            names.Add(name);
            if (String.Equals(name, target, StringComparison.OrdinalIgnoreCase)) matches.Add(item);
        }
        if (list) return "Installed apps:\n" + String.Join("\n", names.OrderBy(n => n, StringComparer.CurrentCultureIgnoreCase));
        if (matches.Count == 0) {
            var suggestions = names.Where(n => n.IndexOf(target, StringComparison.OrdinalIgnoreCase) >= 0).Take(5).ToArray();
            return suggestions.Length == 0 ? "No registered app matched. Say 'list apps' or enter a website address." :
                "Use the full app name: " + String.Join(", ", suggestions) + ".";
        }
        if (matches.Count > 1) return "Windows lists multiple apps with that name. Choose one in the Start menu.";
        if (!confirm("Windows app: " + target)) return "App launch cancelled.";
        ((dynamic)matches[0]).InvokeVerb();
        return "Requested launch of " + target + ".";
    }
    async Task Submit(string value, bool send) {
        if (busy || (!send && String.IsNullOrWhiteSpace(value))) return;
        var currentSession = session; busy = true; Release(); idle.Stop(); Label();
        try {
            if (!send) value = ControlText(value);
            if (!send && (value == "speak slower" || value == "speak faster" ||
                          value == "speak softer" || value == "speak louder")) {
                if (value == "speak slower" || value == "speak faster")
                    voice.Rate = Math.Max(-10, Math.Min(10, voice.Rate + (value == "speak faster" ? 1 : -1)));
                else
                    voice.Volume = Math.Max(10, Math.Min(100, voice.Volume + (value == "speak louder" ? 10 : -10)));
                output.Text = String.Format("Voice rate {0}, volume {1}%.", voice.Rate, voice.Volume);
                Panel(true);
                SpeakReply(output.Text);
                return;
            }
            if (!send) {
                string reply = DesktopCommand(value, target => MessageBox.Show(this, target, "Allow ULTRON to open this?",
                    MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) == MessageBoxResult.Yes);
                if (reply != null) {
                    previousTask = null;
                    output.Text = reply; Panel(true);
                    SpeakReply(reply.StartsWith("Installed apps:\n") ? "Your installed apps are listed." : reply);
                    return;
                }
            }
            var result = send ? await Post("/v2/actions/" + pending + "/approve", new { revision = revision }) :
                await Post("/v2/tasks", new { command = value, parent = previousTask });
            if(currentSession==session)previousTask=Convert.ToString(result["id"]);
            pending = null; approve.Visibility = Visibility.Collapsed;
            string answer = result.ContainsKey("answer") ? Convert.ToString(result["answer"]) : "";
            if (Convert.ToString(result["status"]) == "review") {
                var draft = (Dictionary<string,object>)result["action"];
                pending = Convert.ToString(result["id"]); revision = Convert.ToInt32(result["revision"]);
                approve.Visibility = Visibility.Visible; answer = "Review the proposed action.";
                if (draft.ContainsKey("kind")) {
                    approve.Content = Convert.ToString(draft["kind"]) == "code" ? "Apply reviewed patch" :
                        draft.ContainsKey("fields") ? "Submit application" : "Accept application draft";
                    output.Text = draft.ContainsKey("diff") ? Convert.ToString(draft["diff"])+"\n"+Convert.ToString(draft["tests"]) :
                        Convert.ToString(draft["role"]) + "\n" + draft["url"] + "\n" + draft["cover_letter"];
                    if(draft.ContainsKey("fields"))output.Text+="\n"+new JavaScriptSerializer().Serialize(draft["fields"]);
                } else {
                    approve.Content = "Approve and send";
                    output.Text = String.Format("{0}\nTo: {1}\nSubject: {2}\n{3}",answer,draft["to"],draft["subject"],draft["body"]);
                }
                Panel(true); listening = false;
            } else { output.Text = value + "\n" + answer; Panel(true); }
            if (currentSession == session && pending == null && answer.Length > 0) {
                SpeakReply(answer);
            }
        } catch (Exception ex) { Panel(true); output.Text = ex.Message; }
        finally { busy = false; if (listening && !speaking) Capture(); Label(); }
    }
    [STAThread] public static void Main() {
        bool first;
        using (var mutex = new System.Threading.Mutex(true, "Local\\ULTRON-Overlay", out first)) {
            if (first) new Application().Run(new Overlay());
        }
    }
}

