Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
server = scriptDir & "\server.mjs"
shell.CurrentDirectory = scriptDir
shell.Run "node """ & server & """", 0, False
