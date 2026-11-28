using System;
using System.IO;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Windows.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Collections.Generic;

// Capture PCM in memory and send complete utterances to a loopback whisper.cpp server.
sealed class Microphone : IDisposable {
    [StructLayout(LayoutKind.Sequential, Pack=2)] struct Format {
        public ushort format,channels; public uint rate,bytes; public ushort align,bits,extra;
    }
    [StructLayout(LayoutKind.Sequential)] struct Header {
        public IntPtr data; public uint length,recorded; public UIntPtr user;
        public uint flags,loops; public IntPtr next; public UIntPtr reserved;
    }
    [DllImport("winmm.dll")] static extern uint waveInOpen(out IntPtr h,uint d,ref Format f,IntPtr cb,IntPtr i,uint flags);
    [DllImport("winmm.dll")] static extern uint waveInPrepareHeader(IntPtr h,IntPtr p,int size);
    [DllImport("winmm.dll")] static extern uint waveInAddBuffer(IntPtr h,IntPtr p,int size);
    [DllImport("winmm.dll")] static extern uint waveInUnprepareHeader(IntPtr h,IntPtr p,int size);
    [DllImport("winmm.dll")] static extern uint waveInStart(IntPtr h);
    [DllImport("winmm.dll")] static extern uint waveInReset(IntPtr h);
    [DllImport("winmm.dll")] static extern uint waveInClose(IntPtr h);
    readonly DispatcherTimer tick = new DispatcherTimer { Interval=TimeSpan.FromMilliseconds(50) };
    readonly List<IntPtr> headers = new List<IntPtr>();
    readonly int size=Marshal.SizeOf(typeof(Header));
    readonly MemoryStream samples=new MemoryStream();
    IntPtr device;
    byte[] lead = new byte[0];
    int quiet, voiced, next;
    public event Action<byte[]> Utterance;
    static void Check(uint code) { if(code!=0) throw new IOException("Microphone error "+code); }
    public Microphone() {
        var f=new Format { format=1,channels=1,rate=16000,bytes=32000,align=2,bits=16 };
        Check(waveInOpen(out device,0xffffffff,ref f,IntPtr.Zero,IntPtr.Zero,0));
        try {
            for(int i=0;i<8;i++){
                var p=Marshal.AllocHGlobal(size);
                var h=new Header { data=Marshal.AllocHGlobal(3200),length=3200 };
                Marshal.StructureToPtr(h,p,false); headers.Add(p);
                Check(waveInPrepareHeader(device,p,size)); Check(waveInAddBuffer(device,p,size));
            }
            Check(waveInStart(device)); tick.Tick+=Poll; tick.Start();
        } catch { Dispose(); throw; }
    }
    void Poll(object sender,EventArgs e) {
        while(device!=IntPtr.Zero) {
            var p=headers[next]; var h=(Header)Marshal.PtrToStructure(p,typeof(Header));
            if((h.flags&1)==0) break;
            var data=new byte[h.recorded]; Marshal.Copy(h.data,data,0,data.Length);
            waveInAddBuffer(device,p,size); next=(next+1)%headers.Count;
            double energy=0;
            for(int i=0;i+1<data.Length;i+=2){double v=BitConverter.ToInt16(data,i);energy+=v*v;}
            bool speech=data.Length>0 && energy/(data.Length/2)>750*750;
            if(!speech && samples.Length==0){lead=data;continue;}
            if(samples.Length==0){samples.Write(lead,0,lead.Length);voiced=0;}
            samples.Write(data,0,data.Length);
            if(speech){voiced++;quiet=0;}else{quiet++;}
            if(quiet>=14 || samples.Length>=32000*20) {
                byte[] pcm=samples.ToArray();
                int activeFrames=voiced;
                samples.SetLength(0);quiet=0;voiced=0;lead=new byte[0];
                if(activeFrames>=3 && pcm.Length>=16000 && Utterance!=null)Utterance(pcm);
            }
        }
    }
    public static async Task<string> Transcribe(string address,byte[] pcm) {
        var uri=new Uri(address);
        if(!uri.IsLoopback) throw new InvalidOperationException("Speech server must be on loopback.");
        using(var wav=new MemoryStream()){
            using(var writer=new BinaryWriter(wav,System.Text.Encoding.UTF8,true)){
                writer.Write("RIFF".ToCharArray());writer.Write(36+pcm.Length);writer.Write("WAVEfmt ".ToCharArray());
                writer.Write(16);writer.Write((short)1);writer.Write((short)1);writer.Write(16000);writer.Write(32000);
                writer.Write((short)2);writer.Write((short)16);writer.Write("data".ToCharArray());writer.Write(pcm.Length);writer.Write(pcm);
            }
            using(var http=new HttpClient(new HttpClientHandler{AllowAutoRedirect=false,UseProxy=false}))
            using(var form=new MultipartFormDataContent()){
                form.Add(new ByteArrayContent(wav.ToArray()),"file","command.wav");form.Add(new StringContent("json"),"response_format");
                using(var resp=await http.PostAsync(uri,form)){resp.EnsureSuccessStatusCode();
                    return new JavaScriptSerializer().Deserialize<Dictionary<string,string>>(await resp.Content.ReadAsStringAsync())["text"].Trim();}
            }
        }
    }
    public static async Task<string> TranscribeGoogle(byte[] pcm, string lang) {
        if (pcm == null || pcm.Length == 0) return "";
        System.Net.ServicePointManager.SecurityProtocol |= (System.Net.SecurityProtocolType)3072;
        string key = Environment.GetEnvironmentVariable("ULTRON_GOOGLE_SPEECH_KEY");
        if (String.IsNullOrWhiteSpace(key)) throw new InvalidOperationException("Set ULTRON_GOOGLE_SPEECH_KEY or select Windows Speech.");
        string url = "https://www.google.com/speech-api/v2/recognize?client=chromium&pFilter=0&lang=" +
            Uri.EscapeDataString(String.IsNullOrEmpty(lang) ? "en-US" : lang) + "&key=" + Uri.EscapeDataString(key);
        using (var http = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false, UseProxy = false })) {
            var content = new ByteArrayContent(pcm);
            content.Headers.Add("Content-Type", "audio/l16; rate=16000");
            using (var resp = await http.PostAsync(url, content)) {
                resp.EnsureSuccessStatusCode();
                string body = await resp.Content.ReadAsStringAsync();
                var serializer = new JavaScriptSerializer();
                foreach (var line in body.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)) {
                    var obj = serializer.Deserialize<Dictionary<string, object>>(line);
                    if (obj != null && obj.ContainsKey("result")) {
                        var results = obj["result"] as System.Collections.ArrayList;
                        if (results != null && results.Count > 0) {
                            var first = results[0] as Dictionary<string, object>;
                            if (first != null && first.ContainsKey("alternative")) {
                                var alts = first["alternative"] as System.Collections.ArrayList;
                                if (alts != null && alts.Count > 0) {
                                    var best = alts[0] as Dictionary<string, object>;
                                    if (best != null && best.ContainsKey("transcript"))
                                        return Convert.ToString(best["transcript"]).Trim();
                                }
                            }
                        }
                    }
                }
            }
        }
        return "";
    }
    public void Dispose(){
        tick.Stop();
        if(device==IntPtr.Zero)return;
        waveInReset(device);
        foreach(var p in headers){waveInUnprepareHeader(device,p,size);var h=(Header)Marshal.PtrToStructure(p,typeof(Header));Marshal.FreeHGlobal(h.data);Marshal.FreeHGlobal(p);}
        waveInClose(device);device=IntPtr.Zero;samples.Dispose();
    }
}

