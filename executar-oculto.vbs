' Roda o executar.bat sem janela de console (usado pelo Agendador de Tarefas).
' Espera terminar, para a tarefa aparecer como "Em execução" enquanto envia.
Set fso = CreateObject("Scripting.FileSystemObject")
pasta = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run """" & pasta & "\executar.bat""", 0, True
