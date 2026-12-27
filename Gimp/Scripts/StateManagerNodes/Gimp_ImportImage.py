# -*- coding: utf-8 -*-
#
####################################################
#
# PRISM - Pipeline for animation and VFX projects
#
# www.prism-pipeline.com
#
# contact: contact@prism-pipeline.com
#
####################################################
#
#
# Copyright (C) 2016-2023 Richard Frangenberg
# Copyright (C) 2023 Prism Software GmbH
#
# Licensed under GNU LGPL-3.0-or-later
#
# This file is part of Prism.
#
# Prism is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Prism is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with Prism.  If not, see <https://www.gnu.org/licenses/>.
###########################################################################
###########################################################################
#
#                       Gimp2 Plugin for Prism2
#
#                           Joshua Breckeen
#                              Alta Arts
#                          josh@alta-arts.com
#
###########################################################################


import os
import sys
import re
import logging
from typing import TYPE_CHECKING


from qtpy.QtCore import *
from qtpy.QtGui import *
from qtpy.QtWidgets import *

from PrismUtils.Decorators import err_catcher
from StateUserInterfaces import Gimp_ImportImage_ui

SCRIPT_ROOT = os.path.dirname(os.path.dirname(__file__))
if SCRIPT_ROOT not in sys.path:
    sys.path.insert(0, SCRIPT_ROOT)


logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from PrismCore import PrismCore
    from StateManager import StateManager
    from Prism_Gimp_Functions import Prism_Gimp_Functions
    from PreviewPlayer_GL import PreviewPlayer_GL

#   Global Colors
COLOR_GREEN = QColor(0, 130, 0)
COLOR_YELLOW = QColor(200, 150, 0)
COLOR_ORANGE = QColor(150, 100, 0)
COLOR_RED = QColor(130, 0, 0)
COLOR_BLACK = QColor(0, 0, 0, 0)
COLOR_WHITE = QColor(255, 255, 255, 255)

#   Icon to be used for State
scriptDir = os.path.dirname(os.path.dirname(__file__))
STATE_ICON = os.path.join(scriptDir, "Icons", "Image.png")



class Gimp_ImportImageClass(object):
    className = "Gimp Import"
    listType = "Import"
    stateCategories = {"Import2d": [{"label": className, "stateType": className}]}


    @err_catcher(name=__name__)
    def setup(
        self,
        state:QTreeWidgetItem,
        core: "PrismCore",
        stateManager: "StateManager",
        importPath:str = None,
        stateData:dict = None,
        settings:dict = None,
    ):

        #   Checks if the ATTR Already Exists and Assigns if Not
        self.core = getattr(self, "core", core)
        self.state = getattr(self, "state", state)
        self.stateManager = getattr(self, "stateManager", stateManager)
        self.gimpFuncts: "Prism_Gimp_Functions" = getattr(self, "gimpFuncts", self.core.appPlugin)

        if not self.gimpFuncts.mediaChooser:
            self.gimpFuncts.mediaChooser = ReadMediaDialog(self, self.core)
            self.gimpFuncts.mediaChooser.resize(1500, 800)

        self.stateMode = "AddShot"
        self.taskName = ""
        self.setName = ""
        self.stateStatus = None
        self.trackedLayerName = None

        #   State name stuff
        stateNameTemplate = "{entity}_{version}"
        self.stateNameTemplate = self.core.getConfig(
            "globals",
            "defaultImportStateName",
            configPath=self.core.prismIni,
        ) or stateNameTemplate
        self.e_name.setText(self.stateNameTemplate)

        self.b_browse.setContextMenuPolicy(Qt.CustomContextMenu)
        
        #   Hide unused UI elements
        self.l_name.setVisible(False)
        self.e_name.setVisible(True)
        self.l_class.setVisible(True)
        self.w_autoUpdate.setVisible(False)

        #   Sets colors
        self.oldPalette = self.b_importLatest.palette()
        self.updatePalette = QPalette()
        self.updatePalette.setColor(QPalette.Button, COLOR_ORANGE)
        self.updatePalette.setColor(QPalette.ButtonText, COLOR_WHITE)

        #   Make Version labels Bold
        font = self.l_curVersion.font()
        font.setBold(True)
        self.l_curVersion.setFont(font)

        font = self.l_latestVersion.font()
        font.setBold(True)
        self.l_latestVersion.setFont(font)


    ####   Do one of the following:     ####

        ##   1. Load State from Saved Data
        if stateData is not None:
            self.loadData(stateData)
            logger.debug("Loaded State from Saved Data")

            self.nameChanged()
            self.updateUi()

        ##   2. Opens Media Popup to Select Import
        elif (
            importPath is None
            and stateData is None
            and not settings
            and not self.stateManager.standalone
            ):

            #   Open MediaChooser to Get Import
            requestResult = self.callMediaWindow()

            if requestResult == "Cancelled":
                logger.debug("Media Import cancelled")
                return False
            
            if requestResult == "Empty":
                return False
            
            if not requestResult:
                logger.warning("ERROR: Unable to Import Image from MediaBrowser.")
                self.core.popup("Unable to Import Image from MediaBrowser.")
                return False

            #   Set the Results
            self.setImportPath(requestResult[0])
            self.importData = requestResult[1]

            #   Import the Image
            result = self.importImage(requestResult[0], requestResult[1])

            if not result:
                return False
            
            self.nameChanged()
            self.updateUi()

        ##  If error
        else:
            logger.warning("ERROR: Unable to Import Image.")
            self.core.popup("Unable to Import Image.")
            return False

        getattr(self.core.appPlugin, "sm_import_startup", lambda x: None)(self)

        self.connectEvents()
        self.setToolTips()

        self.stateManager.saveImports()
        self.stateManager.saveStatesToScene()


    @err_catcher(name=__name__)
    def connectEvents(self):
        self.e_name.textChanged.connect(self.nameChanged)
        self.e_name.editingFinished.connect(self.stateManager.saveStatesToScene)
        self.b_browse.clicked.connect(self.browse)
        self.b_browse.customContextMenuRequested.connect(self.openFolder)
        self.b_importLatest.clicked.connect(self.importLatest)
        self.chb_autoUpdate.stateChanged.connect(self.autoUpdateChanged)
        self.e_layerName.editingFinished.connect(
            lambda: self.updateLayerName(self.e_layerName.text())
            )



    #########################
    #       Wrapped         #
    #   Prism Functions     #
    #########################


    #   Returns the version label name from version filepath
    @err_catcher(name=__name__)
    def getMasterVersionLabel(self, filepath:str) -> str:
        '''Returns the version label name from version filepath'''
        return self.core.mediaProducts.getMasterVersionLabel(filepath)
    

    #   Returns highest version context from a given context
    @err_catcher(name=__name__)
    def getLatestVersion(self, context:dict, includeMaster:bool) -> dict:
        '''Returns highest version context from a given context'''
        mediaProducts = self.core.mediaProducts
        return mediaProducts.getLatestVersionFromIdentifier(context, includeMaster=includeMaster)
    

    #   Returns a context from the currently selected version
    @err_catcher(name=__name__)
    def getCurrentVersion(self) -> dict:
        '''Returns a context from the currently selected version in the MediaBrowser'''
        try:
            self.mediaBrowser = self.gimpFuncts.mediaChooser.w_browser
            self.mediaPlayer = self.mediaBrowser.w_preview.mediaPlayer
            return self.mediaBrowser.getCurrentVersion()
        
        except Exception as e:
            logger.warning(f"ERROR:  Unable to get Current Version from Prism Functions:\n\n{e}")
    

    #   Returns a list of AOV dicts for a given context
    @err_catcher(name=__name__)
    def getAOVsFromVersion(self, version:dict) -> list:
        '''Returns a list of AOV dicts for a given context'''
        try:
            return self.core.mediaProducts.getAOVsFromVersion(version)
        except Exception as e:
            logger.warning(f"ERROR:  Unable to get AOVs from Prism Functions:\n\n{e}")


    #   Returns a list of all the image files for a given context
    @err_catcher(name=__name__)
    def getFilesFromContext(self, aovItem:dict) -> list:
        '''Returns a list of all the image files for a given context'''
        try:
            return self.core.mediaProducts.getFilesFromContext(aovItem)
        except Exception as e:
            logger.warning(f"ERROR:  Unable to get Files from Prism Context Functions:\n\n{e}")



    #########################
    #         STATE         #
    #########################

    #   Set State Name and Icon
    @err_catcher(name=__name__)
    def nameChanged(self, text=None):
        name = self.e_name.text()

        if text:
            name = text
        else:
            try:
                name = self.importData['identifier']
            except Exception as e:
                name = text

        #   Set the Name for the State list
        self.e_name.setText(name)
        self.state.setText(0, name)

        #   Add Icon to State name
        self.state.setIcon(0, QIcon(STATE_ICON))

        self.stateManager.saveImports()
        self.stateManager.saveStatesToScene()


    #   Opens Media Chooser to select version
    @err_catcher(name=__name__)
    def browse(self):
        title = "Change Layer Image"
        text = ("Please Note:\n\n"
                "Changing the Layer Image could affect any changes made\n"
                "in Gimp.  Please save the file before changing\n"
                "the images.\n\n\n"
                "Would you like to continue?")

        result = self.core.popupQuestion(text, title)

        if result != "Yes":
            return False

        if self.importData:
            #   Call the MediaWindow with the MediaId
            requestResult = self.callMediaWindow(self.importData)
        else:
            #   Just call without a MediaId
            requestResult = self.callMediaWindow()

        if requestResult == "Cancelled":
            logger.debug("Media Import cancelled")
            return False
        
        if requestResult == "Empty":
            return False
        
        if not requestResult:
            logger.warning("ERROR: Unable to Import Image from MediaBrowser.")
            self.core.popup("Unable to Import Image from MediaBrowser.")
            return False
    
        self.setImportPath(requestResult[0])
        basefile = requestResult[0]
        self.importData = requestResult[1]

        result = self.updateImportedImage(basefile, self.importData)

        self.updateUi()


    @err_catcher(name=__name__)
    def importLatest(self):
        title = "Change Layer Image"
        text = ("Please Note:\n\n"
                "Changing the Layer Image could affect any changes made\n"
                "in Gimp.  Please save the file before changing\n"
                "the images.\n\n\n"
                "Would you like to continue?")

        result = self.core.popupQuestion(text, title)

        if result != "Yes":
            return False

        versionData = self.getLatestVersion(self.importData, includeMaster=True)
        basefile = self.getFilepathFromVersion(versionData)
        self.importData = versionData
        self.setImportPath(basefile)

        result = self.updateImportedImage(basefile, self.importData)

        self.updateUi()


    @err_catcher(name=__name__)
    def openFolder(self, pos):
        path = self.getImportPath()

        if os.path.isfile(path):
            path = os.path.dirname(path)

        self.core.openFolder(path)


    @err_catcher(name=__name__)
    def getImportPath(self):
        path = getattr(self, "importPath", "")
        if path:
            path = os.path.normpath(path)

        return path


    @err_catcher(name=__name__)
    def setImportPath(self, path):
        self.importPath = path
        self.l_text_Current.setToolTip(path)
        self.stateManager.saveImports()
        self.stateManager.saveStatesToScene()


    #   Updates the Auto-update UI
    @err_catcher(name=__name__)
    def autoUpdateChanged(self, checked):
        self.w_importLatest.setVisible(not checked)

        try:
            if checked:
                curVersion, latestVersion = self.checkLatestVersion()
                if self.chb_autoUpdate.isChecked():
                    if (curVersion.get("version")
                        and latestVersion.get("version")
                        and curVersion["version"] != latestVersion["version"]
                        ):
                        self.importLatest(refreshUi=True, selectedStates=False)

            self.stateManager.saveImports()
            self.stateManager.saveStatesToScene()

        except Exception as e:
            logger.warning(f"ERROR:  AutoUpdate Change failed:\n\n{e}")


    @err_catcher(name=__name__)
    def runSanityChecks(self, cachePath):
        result = True

        if getattr(self.core.appPlugin, "hasFrameRange", True):
            result = self.checkFrameRange(cachePath)

        if not result:
            return False

        return True

   

    #########################
    #     MEDIA BROWSER     #
    #########################

    #   Opens the Custom MediaBrowser Window to Choose Import
    @err_catcher(name=__name__)
    def callMediaWindow(self, itemData=None):
        #   Sets Objects
        self.mediaBrowser = self.gimpFuncts.mediaChooser.w_browser
        self.mediaPlayer = self.mediaBrowser.w_preview.mediaPlayer

        #   If passed itemData, navigate to the Media Item
        if itemData:
            try:
                #   Navigate to the correct tab/table
                self.mediaBrowser.navigateToEntity(itemData)

                #   Get the item title
                mediaId = (itemData.get("identifier")
                        or itemData.get("mediaId")
                        or itemData.get("displayName")
                        )

                #   Find and select the Identifier
                items = self.mediaBrowser.tw_identifier.findItems(
                    mediaId,
                    Qt.MatchFlag(Qt.MatchExactly & Qt.MatchCaseSensitive ^ Qt.MatchRecursive)
                    )
                
                if items:
                    self.mediaBrowser.tw_identifier.setCurrentItem(items[0])
                    
            except Exception as e:  
                logger.debug(f"ERROR:  Unable to navigate to State's entity in the MediaBrowser:\n\n{e}")

        self.selResult = None

        #   Connects clicked signal
        self.gimpFuncts.mediaChooser.mediaSelected.connect(lambda selResult: self.setSelectedMedia(selResult))

        #   Calls the MediaBrowser and receives result
        result = self.gimpFuncts.mediaChooser.exec_()

        #   If cancelled
        if result == QDialog.Rejected:
            return "Cancelled"
        
        #   If error
        if not self.selResult:
            return False

        #   Gets the result
        clicked = self.selResult[0]
        selectedData = self.selResult[1]
        self.importData = selectedData

        previewPath = self.getCurrentPreviewPath()
        previewContext = self.getCurrentPreviewContext()

        #   Makes funct call based on what was clicked (Identifier or Version)
        if clicked == "version":
            versionData = self.getCurrentVersion()
            if not versionData and isinstance(selectedData, dict):
                versionData = selectedData

            basefile = previewPath
            if not basefile and previewContext:
                basefile = self.getFilepathFromSelection(previewContext)
            if not basefile:
                basefile = self.getFilepathFromSelection(selectedData)
            if not basefile and versionData:
                basefile = self.getFilepathFromSelection(versionData)
            if not basefile and versionData:
                basefile = self.getFilepathFromVersion(versionData)

        elif clicked == "identifier":
            versionData = self.getLatestVersion(selectedData, includeMaster=True)
            basefile = self.getFilepathFromVersion(versionData)

        else:
            versionData = self.getCurrentVersion()
            if not versionData and isinstance(selectedData, dict):
                versionData = selectedData

            basefile = previewPath
            if not basefile and previewContext:
                basefile = self.getFilepathFromSelection(previewContext)
            if not basefile:
                basefile = self.getFilepathFromSelection(selectedData)
            if not basefile and versionData:
                basefile = self.getFilepathFromVersion(versionData)

        if not basefile:
            return False

        if not result:
            return False
        
        if result == "Empty":
            return False
        
        else:
            return basefile, versionData


    #   Returns the Currently Previewed Media Filepath in the MediaBrowser
    @err_catcher(name=__name__)
    def getCurrentPreviewPath(self) -> str | None:
        try:
            mediaBrowser = self.gimpFuncts.mediaChooser.w_browser
            mediaVersionPlayer = mediaBrowser.w_preview
            mediaPlayer = mediaVersionPlayer.mediaPlayer

        except Exception:
            return None

        if callable(getattr(mediaPlayer, "frameNumberToPos", None)):
            currentFile = mediaPlayer.getCurrentFilepath()
            if currentFile and os.path.isfile(currentFile):
                return os.path.normpath(currentFile)
            return None

        seq = list(getattr(mediaPlayer, "seq", []) or [])
        if seq:
            frameIdx = mediaPlayer.getCurrentFrame()
            if frameIdx is None:
                frameIdx = 0

            frameIdx = max(0, min(int(frameIdx), len(seq) - 1))
            currentFile = seq[frameIdx]
            if os.path.isfile(currentFile):
                return os.path.normpath(currentFile)

        return None


    #   Returns Current MediaBrowser Context in Priority: channel, source, aov
    @err_catcher(name=__name__)
    def getCurrentPreviewContext(self) -> dict | None:
        try:
            mediaVersionPlayer = self.gimpFuncts.mediaChooser.w_browser.w_preview
        except Exception:
            return None

        return (
            mediaVersionPlayer.getCurrentFilelayer()
            or mediaVersionPlayer.getCurrentSource()
            or mediaVersionPlayer.getCurrentAOV()
        )


    #   Resolve a Filepath from Selected Context
    @err_catcher(name=__name__)
    def getFilepathFromSelection(self, selectionContext:dict) -> str | None:
        if not isinstance(selectionContext, dict):
            return None

        mediaFiles = self.core.mediaProducts.getFilesFromContext(selectionContext) or []
        validFiles = self.core.media.filterValidMediaFiles(mediaFiles)
        if not validFiles:
            return None

        validFiles = sorted(
            validFiles,
            key=lambda x: x if "cryptomatte" not in os.path.basename(x) else "zzz" + x,
        )
        return os.path.normpath(validFiles[0])



    #########################
    #          UI           #
    #########################

    @err_catcher(name=__name__)
    def setToolTips(self):
        tip = "Media Identifier of Imported Shot"
        self.e_name.setToolTip(tip)

        tip = "Opens the Media Browser to select a specific version"
        self.b_browse.setToolTip(tip)

        tip = "Will import the latest version of the media."
        self.b_importLatest.setToolTip(tip)

        tip = ("Name of Layer in Gimp for this Image.\n\n"
               "You may change the name and it will be\n"
               "reflected in Gimp.  Also the version\n"
               "number (if any) will be updated with changes\n"
               "to the selected version.")
        self.l_layerName.setToolTip(tip)
        self.e_layerName.setToolTip(tip)
        

    def getFilepathFromVersion(self, versionContext):
        aovs = self.core.mediaProducts.getAOVsFromVersion(versionContext)

        if aovs:
            mediaFiles = self.core.mediaProducts.getFilesFromContext(aovs[0])

        else:
            basePath = versionContext["path"]
            mediaFiles = [
                os.path.join(basePath, f)
                for f in os.listdir(basePath)
                if os.path.isfile(os.path.join(basePath, f))
            ]
            mediaFiles = sorted(mediaFiles)

        validFiles = self.core.media.filterValidMediaFiles(mediaFiles)
        if not validFiles:
            return None

        return validFiles[0]


    #   Sets the Selected Result from the MediaChooser
    @err_catcher(name=__name__)
    def setSelectedMedia(self, selResult):        
        self.selResult = selResult


    #   Updates the Layer Name in GIMP
    @err_catcher(name=__name__)
    def updateLayerName(self, newName=None):
        #   Gets Layer Tattoo from the State
        layerTattoo = getattr(self, "layerTattoo", None)
        if layerTattoo is None:
            return

        if newName is not None:
            newName = newName.strip()
            if not newName:
                return

            #   Call for Rename in GIMP
            confirmed = self.gimpFuncts.renameLayer(
                self,
                newName,
                layerTattoo=layerTattoo,
            )

            #   Update the State and UI
            if confirmed:
                self.importData["layerName"] = confirmed
                self.trackedLayerName = confirmed

                self.e_layerName.blockSignals(True)
                self.e_layerName.setText(confirmed)
                self.e_layerName.blockSignals(False)

                self.stateManager.saveStatesToScene()

        else:
            #   Name Not Passed — Get Current Name from GIMP
            current_name = self.gimpFuncts.getLayerName(
                self,
                layerTattoo=layerTattoo,
            )

            if current_name is not None:
                self.importData["layerName"] = current_name
                self.trackedLayerName = current_name
                self.e_layerName.blockSignals(True)
                self.e_layerName.setText(current_name)
                self.e_layerName.blockSignals(False)


    #   Finds and Changes the Version Suffix (_v001, _v002, _master)
    @err_catcher(name=__name__)
    def updateNameVersion(self, currentName:str, newVerStr:str) -> str | None:
        verPadding = self.core.versionPadding

        pattern = rf"(_v\d{{{verPadding}}}|_master)"
        matches = list(re.finditer(pattern, currentName or ""))

        if matches and newVerStr:
            last_match = matches[-1]
            start, end = last_match.span()

            newName = (
                (currentName or "")[:start]
                + f"_{newVerStr}"
                + (currentName or "")[end:]
            )

            return newName

        else:
            return None


    @err_catcher(name=__name__)
    def setStateColor(self, status):
        if status == "ok":
            statusColor = COLOR_GREEN
        elif status == "warning":
            statusColor = COLOR_ORANGE
        elif status == "error":
            statusColor = COLOR_RED
        else:
            statusColor = COLOR_BLACK

        self.statusColor = statusColor
        self.stateManager.tw_import.repaint()


    @err_catcher(name=__name__)
    def updateUi(self):
        self.updateLayerName()

        versions = self.checkLatestVersion()
        if not versions:
            logger.debug("Skipped setting Latest Version Status")
            return

        if versions:
            curVersion, latestVersion = versions
        else:
            curVersion = latestVersion = ""

        if curVersion.get("version") == "master":
            filepath = self.getImportPath()
            curVersionName = self.getMasterVersionLabel(filepath)
        else:
            curVersionName = curVersion.get("version")

        if latestVersion.get("version") == "master":
            filepath = latestVersion["path"]
            latestVersionName = self.getMasterVersionLabel(filepath)
        else:
            latestVersionName = latestVersion.get("version")

        self.l_curVersion.setText(curVersionName or "-")
        self.l_latestVersion.setText(latestVersionName or "-")

        self.stateStatus = "error"

        if self.chb_autoUpdate.isChecked():
            if curVersionName and latestVersionName and curVersionName != latestVersionName:
                self.importLatest(refreshUi=False, selectedStates=False)

            if latestVersionName:
                self.stateStatus = "ok"
        else:
            useSS = getattr(self.core.appPlugin, "colorButtonWithStyleSheet", False)

            if (
                curVersionName
                and latestVersionName
                and curVersionName != latestVersionName
                and not curVersionName.startswith("master")
            ):
                self.stateStatus = "warning"
                if useSS:
                    self.b_importLatest.setStyleSheet(
                        "QPushButton { background-color: rgb(200,100,0); }"
                    )
                else:
                    self.b_importLatest.setPalette(self.updatePalette)
            else:
                if curVersionName and latestVersionName:
                    self.stateStatus = "ok"

                if useSS:
                    self.b_importLatest.setStyleSheet(
                        "QPushButton { background-color: rgb(0, 130, 0); }"
                    )
                else:
                    self.b_importLatest.setPalette(self.oldPalette)

        self.nameChanged()
        self.setStateColor(self.stateStatus)

        getattr(self.core.appPlugin, "sm_import_updateUi", lambda x: None)(self)

        self.stateManager.saveImports()
        self.stateManager.saveStatesToScene()



    #########################
    #         DATA          #
    #########################

    @err_catcher(name=__name__)
    def loadData(self, data):
        self.importData = data

        if "statename" in data:
            self.e_name.setText(data["statename"])

        if "taskname" in data:
            self.taskName = data["taskname"]

        if "setname" in data:
            self.setName = data["setname"]

        if "autoUpdate" in data:
            checked = eval(data["autoUpdate"])
            self.chb_autoUpdate.setChecked(checked)
            self.autoUpdateChanged(checked)

        if "filepath" in data:
            data["filepath"] = getattr(
                self.core.appPlugin, "sm_import_fixImportPath", lambda x: x
            )(data["filepath"])
            self.setImportPath(data["filepath"])

        self.e_layerName.blockSignals(True)
        self.e_layerName.setText(data.get("layerName") or "")
        self.e_layerName.blockSignals(False)

        self.trackedLayerName = (
            data.get("trackedLayerName")
            or data.get("layerName")
        )

        tattoo = data.get("layerTattoo")
        self.layerTattoo = int(tattoo) if tattoo is not None else None

        self.core.callback("onStateSettingsLoaded", self, data)


    @err_catcher(name=__name__)
    def getStateProps(self):
        self.importData["statename"] = self.e_name.text()
        self.importData["statemode"] = self.stateMode
        self.importData["trackedLayerName"] = self.trackedLayerName
        self.importData["filepath"] = self.getImportPath()
        self.importData["autoUpdate"] = str(self.chb_autoUpdate.isChecked())
        self.importData["taskname"] = self.taskName
        self.importData["layerName"] = self.e_layerName.text()
        self.importData["layerTattoo"] = getattr(self, "layerTattoo", None)

        return self.importData


    @err_catcher(name=__name__)
    def checkLatestVersion(self):
        try:
            path = self.getImportPath()

            curVerData = {"version": self.importData["version"], "path": path}

            latestVerDict = self.getLatestVersion(self.importData, includeMaster=True)

            lastestVerName = latestVerDict["version"]
            lastestVerPath = latestVerDict["path"]

            if latestVerDict:
                latestVersionData = {"version": lastestVerName, "path": lastestVerPath}
            else:
                latestVersionData = {}
            
            #   Sets Tooltips
            curVerPath = curVerData["path"]
            self.l_text_Current.setToolTip(curVerPath)
            self.l_curVersion.setToolTip(curVerPath)

            latestVerPath = latestVersionData["path"]
            self.l_text_Latest.setToolTip(latestVerPath)
            self.l_latestVersion.setToolTip(latestVerPath)

            return curVerData, latestVersionData
        
        except:
            logger.debug("ERROR:  Unable to get Latest Version.")
            return None


    #########################
    #        IMPORT         #
    #########################


    @err_catcher(name=__name__)
    def importImage(self, basefile, versionData):
        try:
            result = self.gimpFuncts.importImage(self, basefile, versionData)

            if not result:
                return False

            #   Extract Layer Name and Layer Tattoo from the response
            if isinstance(result, dict):
                layer_name = result.get("layerName") or ""
                layer_tattoo = result.get("layerTattoo")

            else:
                layer_name = str(result) if result is not True else ""
                layer_tattoo = None

            #   Store State Data
            self.layerTattoo = layer_tattoo
            self.trackedLayerName = layer_name
            self.importData["layerName"] = layer_name
            self.importData["layerTattoo"] = layer_tattoo

            #   Populate the Layer Name Text Box
            self.e_layerName.blockSignals(True)
            self.e_layerName.setText(layer_name)
            self.e_layerName.blockSignals(False)

            return layer_name or True

        except Exception as e:
            logger.warning(f"ERROR:  Unable to Import Image:\n\n{e}")
            self.core.popup("Unable to Import Image.")
            return False


    @err_catcher(name=__name__)
    def updateImportedImage(self, basefile, versionData):
        try:
            #   Get Image Layer Tattoo from the State
            layerTattoo = getattr(self, "layerTattoo", None)
            
            if layerTattoo is not None:
                current_layerName = (
                    getattr(self, "trackedLayerName", None)
                    or self.e_layerName.text().strip()
                )
                current_layerName = re.sub(r"\s#\d+$", "", str(current_layerName or ""))
                desired_layerName = self.updateNameVersion(
                    current_layerName,
                    (versionData or {}).get("version"),
                )

                #   Layer Already Exists - Replace with the New Version
                result = self.gimpFuncts.replaceLayerImage(
                    self,
                    newFilePath=basefile,
                    versionData=versionData,
                    layerTattoo=layerTattoo,
                    desiredLayerName=desired_layerName,
                )
                
                if result:
                    #   Update the State Data with the New Layer Name and Tattoo
                    if isinstance(result, dict):
                        updated_layer_name = result.get("layerName")
                        updated_layer_tattoo = result.get("layerTattoo")

                        if updated_layer_name:
                            self.trackedLayerName = updated_layer_name
                            self.importData["layerName"] = updated_layer_name
                            self.e_layerName.blockSignals(True)
                            self.e_layerName.setText(str(updated_layer_name))
                            self.e_layerName.blockSignals(False)

                        if updated_layer_tattoo is not None:
                            self.layerTattoo = updated_layer_tattoo
                            self.importData["layerTattoo"] = updated_layer_tattoo

                    #   Update State Data with New Version Info
                    merged_data = dict(versionData or {})
                    merged_data["layerName"] = getattr(self, "trackedLayerName", None)
                    merged_data["layerTattoo"] = getattr(self, "layerTattoo", None)
                    self.importData = merged_data
                    self.setImportPath(basefile)

                    logger.debug(f"Updated layer to new version: {(versionData or {}).get('version')}")
                    return True
                
                else:
                    logger.warning("Failed to replace layer image with new version")
                    self.core.popup("Failed to update layer image.")
                    return False
            
            else:
                #   No Layer Exists Yet - Just Import
                result = self.importImage(basefile, versionData)
                
                if result:
                    #   Update State Data with New Version Info
                    self.importData = versionData
                    self.setImportPath(basefile)
                    logger.debug(f"Imported new layer for version: {(versionData or {}).get('version')}")
                    return True
                
                else:
                    logger.warning("Failed to import new image")
                    return False
        
        except Exception as e:
            logger.warning(f"ERROR:  Unable to update imported image:\n\n{e}")
            self.core.popup("Unable to update imported image.")
            return False


    @err_catcher(name=__name__)
    def preDelete(self, item):
        title = "Delete Layer"
        text = ("Would you like to delete the Layer in the Gimp File?")

        result = self.core.popupQuestion(text, title)

        if result == "Yes":
            try:
                self.gimpFuncts.deleteLayer(
                    self,
                    self.trackedLayerName,
                    versionData=getattr(self, "importData", {}),
                    layerTattoo=getattr(self, "layerTattoo", None),
                )

            except Exception as e:
                logger.warning(f"ERROR:  Unable to delete Layer:\n\n{e}")
                self.core.popup("Unable to delete Layer.")
                return False



#########################################################
##   Custom MediaBrowser to Choose Images to Import    ##
class ReadMediaDialog(QDialog):
    '''Custom MediaBrowser to Choose Images to Import.'''

    mediaSelected = Signal(object)

    def __init__(self, state, core):
        super(ReadMediaDialog, self).__init__()
        self.state:QTreeWidgetItem = state
        self.stateManager:StateManager = self.state.stateManager
        self.gimpFuncts:Prism_Gimp_Functions = self.state.gimpFuncts
        self.core:PrismCore = core

        self.isValid = False
        self.chooserGlPlayer = None
        self.setupUi()


    @err_catcher(name=__name__)
    def setupUi(self):
        title = "Select Media"
        self.setWindowTitle(title)
        self.core.parentWindow(self)

        import MediaBrowser
        self.w_browser = MediaBrowser.MediaBrowser(core=self.core)
        self.w_browser.headerHeightSet = True
        player:PreviewPlayer_GL = self.w_browser.w_preview.mediaPlayer

        if (getattr(self.w_browser, "projectBrowser", None) is None
                and callable(getattr(player, "checkMediaTabActive", None))
                and callable(getattr(player, "onTabChanged", None))):
            self.chooserGlPlayer = player
            player.checkMediaTabActive = self.isVisible
            player.timer_cacheRescan.timeout.disconnect(player.checkRescan)
            # player.timer_cacheRescan.timeout.connect(self.checkChooserPreviewRescan)

        ##   Disconnect native function of showing versionInfo, and connect to import the version
        ##   This is disabled unless the main code gets something connected to the ID table list widget
        # self.w_browser.tw_identifier.itemDoubleClicked.disconnect()
        self.w_browser.tw_identifier.itemDoubleClicked.connect(self.ident_dblClk)
        self.w_browser.lw_version.itemDoubleClicked.disconnect()
        self.w_browser.lw_version.itemDoubleClicked.connect(self.ver_dblClk)

        #   Disconnect native right-click-list and connect custom
        self.w_browser.tw_identifier.customContextMenuRequested.disconnect()
        # self.w_browser.tw_identifier.customContextMenuRequested.connect(self.customRclList)

        #   Create main window
        self.lo_main = QVBoxLayout()
        self.setLayout(self.lo_main)

        #   Create bottom layout
        self.lo_bottom = QHBoxLayout()

        #   Add instructions label text to bottom
        instructionsText = ("      Double-click Identifier to Import Latest Version      --      "
                            "Double-click Version to Load Version into State")
        l_instructions = QLabel(instructionsText)

        #   Add button box
        self.bb_main = QDialogButtonBox()
        self.bb_main.addButton("Import Selected", QDialogButtonBox.AcceptRole)
        ##  vvvvv    Disabled until functions added  vvvvvvvv    ##
        # self.bb_main.addButton("Import Custom", QDialogButtonBox.AcceptRole)
        # self.bb_main.addButton("Open Project Browser", QDialogButtonBox.AcceptRole)
        ##  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^   ##
        self.bb_main.addButton("Cancel", QDialogButtonBox.RejectRole)
        self.bb_main.clicked.connect(self.buttonClicked)

        # Add widgets to the bottom layout
        self.lo_bottom.addWidget(l_instructions)
        self.lo_bottom.addStretch()  # Expanding spacer
        self.lo_bottom.addWidget(self.bb_main)

        #   Add main Browser to window
        self.lo_main.addWidget(self.w_browser)
        # Add bottom layout to window
        self.lo_main.addLayout(self.lo_bottom)

        tip = ("Double-click Identifier to Load\n"
               "and Import the Latest Version.")
        self.w_browser.tw_identifier.setToolTip(tip)

        tip = ("Double-click Version to Load\n"
               "the Version into the State.")
        self.w_browser.lw_version.setToolTip(tip)

        tip = ("Single-selection:  load the selected version into the State.")
        self.bb_main.setToolTip(tip)


    #   Handles the Show Event for the Dialog
    def showEvent(self, event):
        super(ReadMediaDialog, self).showEvent(event)

        player = self.chooserGlPlayer

        if player:
            player.onTabChanged(0)
            if player.cacheRescanEnabled and player.MediaData.mediaFiles:
                player.timer_cacheRescan.start(player.rescanIntervalMs)


    #   Handles the Hide Event for the Dialog
    def hideEvent(self, event):
        super(ReadMediaDialog, self).hideEvent(event)

        player = self.chooserGlPlayer
        
        if player:
            player.timer_cacheRescan.stop()
            player.onTabChanged(0)


    #   Handles clicked buttons
    @err_catcher(name=__name__)
    def buttonClicked(self, button:QPushButton):
        if button == "select" or button.text() == "Import Selected":
            self.handelImportButton()

        elif button.text() == "Import Custom":
            self.core.popup("Not Yet Implemented")                                      #    TESTING

        elif button.text() == "Open Project Browser":                                   #   TODO
            self.reject()
            self.openProjectBrowser()

        elif button.text() == "Cancel":
            self.reject()

        else:
            self.reject()


    #   Handles if the Import Selected button clicked
    def handelImportButton(self):
        selectedItems = self.w_browser.tw_identifier.selectedItems()

        if len(selectedItems) == 0:
            self.core.popup("No Items Selected")

        if len(selectedItems) == 1:
            data = self.w_browser.getCurrentSource()
            if not data:
                data = self.w_browser.getCurrentAOV()
                if not data:
                    data = self.w_browser.getCurrentVersion()
                    if not data:
                        data = self.w_browser.getCurrentIdentifier()

            if not data:
                msg = "Invalid version selected."
                self.core.popup(msg, parent=self)
                return
            
            selResult = ["version", data]

            self.mediaSelected.emit(selResult)
            self.accept()

        # elif len(selectedItems) > 1:
        #     self.handleRclImport(selectedItems)


    #   Handle import from custom RCL
    # @err_catcher(name=__name__)
    # def handleRclImport(self, selectedItems):
    #     #   Close Dialogue
    #     self.reject()

    #     #   If single item, import directly in this state
    #     if len(selectedItems) == 1:
    #         self.ident_dblClk(selectedItems[0])
    #     #   If multiple items, call the import through the main plugin
    #     elif len(selectedItems) > 1:
    #         for item in selectedItems:
    #             iData = item.data(0, Qt.UserRole)
    #             self.fuseFuncts.addImportState(self.stateManager, "Image_Import", useUi=False, settings=iData)
    #     else:
    #         logger.debug("No Media Items Selected")


    #   Sends data back to the main code to import the latest version
    @err_catcher(name=__name__)
    def ident_dblClk(self, item:QListWidgetItem, column:int=None):
        #   Get Item Data
        data = item.data(0, Qt.UserRole)

        #   Return if No Data or is a Group (folder)
        if not data or data.get("isGroup") is True:
            return

        selResult = ["identifier", item.data(0, Qt.UserRole)]

        self.mediaSelected.emit(selResult)
        self.accept() 


    #   Sends data back to main code to populate the version
    @err_catcher(name=__name__)
    def ver_dblClk(self, item:QListWidgetItem, column:int=None) -> None:
        data = self.w_browser.getCurrentSource()

        if not data:
            data = self.w_browser.getCurrentAOV()
            if not data:
                data = self.w_browser.getCurrentVersion()
                if not data:
                    data = self.w_browser.getCurrentIdentifier()

        if not data:
            msg = "Invalid version selected."
            self.core.popup(msg, parent=self)
            return
        
        selResult = ["version", data]

        self.mediaSelected.emit(selResult)
        self.accept()  


    @err_catcher(name=__name__)
    def openProjectBrowser(self):
        self.core.projectBrowser()
        if self.core.pb:
            self.core.pb.showTab("Libraries")
