<#
.SYNOPSIS
Met le site à jour sur alwaysdata, méthode git (docs/deploiement.md, sections 6 et 7.2).

.DESCRIPTION
Après git push, depuis le dossier du projet :
1. python scripts/verifier_web.py ; arrêt si un contrôle échoue ;
2. scp des fichiers de web/data/ (générés, ignorés par git) vers ~/DEPOT/web/data/ ;
3. git pull --ff-only dans ~/DEPOT sur alwaysdata, par ssh ; le commit en ligne doit être le commit local.
Le compte est passé en paramètre : aucun identifiant dans le dépôt. scp et ssh demandent
chacun le mot de passe du compte, sauf si une clé SSH est déposée sur alwaysdata.

.EXAMPLE
.\scripts\deployer.ps1 -Compte moncompte

.EXAMPLE
.\scripts\deployer.ps1 -Compte moncompte -WhatIf    # contrôles seulement : rien n'est envoyé
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    # Nom du compte alwaysdata : l'hôte est ssh-COMPTE.alwaysdata.net.
    [Parameter(Mandatory)]
    [ValidatePattern('^[a-z0-9][a-z0-9_-]*$')]
    [string]$Compte,

    # Dossier du clone dans le home alwaysdata (section 6.5).
    [ValidatePattern('^[A-Za-z0-9._-]+$')]
    [string]$Depot = 'Projet_webmapping_deces'
)

$ErrorActionPreference = 'Stop'

function Assert-Reussite([string]$Etape) {
    if ($LASTEXITCODE -ne 0) { throw "$Etape : échec (code de sortie $LASTEXITCODE)" }
}

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if (git status --porcelain) {
        throw "Modifications non commitées : commiter (et pousser) d'abord, pour que le site en ligne corresponde à un commit."
    }

    Write-Host '1. Contrôle de web/'
    $python = '.\.venv\Scripts\python.exe'
    if (-not (Test-Path $python)) { $python = 'python' }
    & $python scripts/verifier_web.py
    Assert-Reussite 'verifier_web.py'

    $hote = "$Compte@ssh-$Compte.alwaysdata.net"
    $donnees = @(Get-ChildItem 'web\data' -File | Where-Object Name -ne '.gitkeep' | ForEach-Object { "web/data/$($_.Name)" })
    $cible = "${hote}:$Depot/web/data/"
    if ($PSCmdlet.ShouldProcess($cible, "2. scp de $($donnees -join ', ')")) {
        Write-Host "2. Envoi de $($donnees -join ', ')"
        & scp @donnees $cible
        Assert-Reussite 'scp'
    }

    $commande = "cd ~/$Depot && git pull --ff-only && git rev-parse HEAD"
    if ($PSCmdlet.ShouldProcess($hote, "3. ssh : $commande")) {
        Write-Host "3. git pull dans ~/$Depot"
        $sortie = @(& ssh $hote $commande)
        Assert-Reussite 'ssh et git pull'
        $sortie | Select-Object -SkipLast 1 | ForEach-Object { Write-Host $_ }
        $enLigne = "$($sortie[-1])".Trim()
        $local = git rev-parse HEAD
        if ($enLigne -ne $local) {
            throw "Le commit en ligne ($enLigne) n'est pas le commit local ($local) : git push a-t-il été fait ?"
        }
        Write-Host "En ligne : $(git log -1 --oneline), sur https://$Compte.alwaysdata.net/"
        Write-Host 'Reste la liste de vérification : docs/deploiement.md, section 8.'
    }
}
finally {
    Pop-Location
}
