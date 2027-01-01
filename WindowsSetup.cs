using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Diagnostics;
using System.Windows.Forms;
using Microsoft.Win32;
[assembly: AssemblyVersion("6.36.4.0")]
class Setup {
    const string Product="MH PDF Editor";
    const string Exe=Product+".exe";
    const string Uninstall=@"Software\Microsoft\Windows\CurrentVersion\Uninstall\{403BD81D-0578-4C1D-95CB-F925C83317C3}_is1";
    static string VersionText=Assembly.GetExecutingAssembly().GetName().Version.ToString(3);
    static string InstalledRoot(){
        using(var key=Registry.CurrentUser.OpenSubKey(Uninstall)){
            string path=key==null?null:key.GetValue("InstallLocation") as string;
            if(!String.IsNullOrEmpty(path)&&File.Exists(Path.Combine(path,Exe))){
                var dir=new DirectoryInfo(path);
                if(dir.Parent.Name=="Versions"&&dir.Parent.Parent.Name==Product)return dir.Parent.Parent.FullName;
            }
        }
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs",Product);
    }
    static void Register(string dir){
        string exe=Path.Combine(dir,Exe);
        dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        foreach(var folder in new[]{Environment.SpecialFolder.DesktopDirectory,Environment.SpecialFolder.Programs}){
            dynamic link=shell.CreateShortcut(Path.Combine(Environment.GetFolderPath(folder),Product+".lnk"));
            link.TargetPath=exe;link.IconLocation=exe+",0";link.WorkingDirectory=dir;link.Save();
        }
        foreach(string key in new[]{@"Applications\"+Exe,"MHPDFEditor.Document"}){
            using(var k=Registry.CurrentUser.CreateSubKey(@"Software\Classes\"+key+@"\shell\open\command"))
                k.SetValue("","\""+exe+"\" \"%1\"");
        }
        using(var k=Registry.CurrentUser.CreateSubKey(@"Software\Classes\MHPDFEditor.Document\DefaultIcon"))
            k.SetValue("",exe+",0");
        using(var k=Registry.CurrentUser.OpenSubKey(Uninstall,true)){
            if(k!=null){
                k.SetValue("InstallLocation",dir+"\\");k.SetValue("DisplayIcon",exe);k.SetValue("DisplayVersion",VersionText);
            }
        }
    }
    [STAThread]
    static int Main(string[] args){
        bool update=args.Length==2&&args[0]=="/update";
        bool test=args.Length==2&&args[0]=="/test";
        try{
            string root=test?Path.GetFullPath(args[1]):InstalledRoot();
            if(update&&!String.Equals(Path.GetFullPath(args[1]),root,StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Installation location changed.");
            if(test&&Directory.Exists(root))throw new IOException("Choose an unused test directory.");
            string versions=Path.Combine(root,"Versions");
            string target=Path.Combine(versions,VersionText);
            if(!test&&!update&&MessageBox.Show("Install "+Product+" "+VersionText+" for this user?\n\n"+target+
                "\n\nCreates Desktop and Start menu shortcuts. Checks GitHub automatically for verified updates.",
                Product,MessageBoxButtons.OKCancel)!=DialogResult.OK)return 1;
            Directory.CreateDirectory(versions);
            foreach(string folder in Directory.GetDirectories(versions)){
                Version other;
                if(Version.TryParse(Path.GetFileName(folder),out other)&&other>new Version(VersionText)&&File.Exists(Path.Combine(folder,Exe)))
                    throw new IOException("A newer version is already installed.");
            }
            if(Directory.Exists(target))throw new IOException("Version "+VersionText+" is already present. No files replaced.");
            string stage=Path.Combine(versions,"stage-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(stage);
            try{
                using(var data=Assembly.GetExecutingAssembly().GetManifestResourceStream("package.zip"))
                using(var zip=new ZipArchive(data,ZipArchiveMode.Read))zip.ExtractToDirectory(stage);
                string exe=Path.Combine(stage,Exe);
                if(FileVersionInfo.GetVersionInfo(exe).FileVersion!=VersionText)throw new IOException("Unexpected app version.");
                var start=new ProcessStartInfo(exe,"--self-test"){UseShellExecute=false,WorkingDirectory=stage};
                string temp=Path.Combine(stage,"setup-check");
                Directory.CreateDirectory(temp);
                start.EnvironmentVariables["MH_PDF_DATA"]=temp;
                start.EnvironmentVariables["TEMP"]=temp;start.EnvironmentVariables["TMP"]=temp;
                using(var proc=Process.Start(start)){
                    if(!proc.WaitForExit(90000)){proc.Kill();throw new IOException("Startup check timed out.");}
                    if(proc.ExitCode!=0)throw new IOException("Startup check failed.");
                }
                Directory.Delete(temp,true);
                Directory.Move(stage,target);
            }finally{if(Directory.Exists(stage))Directory.Delete(stage,true);}
            if(!test)Register(target);
            if(!test&&!update)MessageBox.Show(Product+" is ready. Open it from your desktop.",Product);
            return 0;
        }catch(Exception e){
            if(!test&&!update)MessageBox.Show(e.Message,Product);
            return 2;
        }
    }
}
