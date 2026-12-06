#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import re

from cleep.libs.configs.config import Config


class Asoundrc(Config):
    """
    Handles .asoundrc file from connected account

    It handles:
     - default playback device configuration
     - default capture device configuration

    Deprecated:
        This library is deprecated and will be removed. Please use EtcAsoundConf instead.
    """

    CONF = "~/.asoundrc"

    CACHE_DURATION = 5.0

    DEFAULT_CONF = """pcm.!default {
    type hw
    card %(card_id)s
    device %(device_id)s
}

ctl.!default {
    type hw           
    card %(card_id)s
}"""
    PCM_SECTION = "pcm.!default"
    CTL_SECTION = "ctl.!default"

    def __init__(self, cleep_filesystem):
        """
        Constructor

        Args:
            cleep_filesystem (CleepFilesystem): CleepFilesystem instance
        """
        Config.__init__(self, cleep_filesystem, None, "", False)

        # members
        self.logger = logging.getLogger(self.__class__.__name__)
        # self.logger.setLevel(logging.DEBUG)
        self.__playback_devices = {}
        self.timestamp = None

    def get_raw_configuration(self):
        """
        Get raw configuration with all sections

        Args:
            command (string): command to execute

        Returns:
            dict: dict of outputs::

                {
                    config section: {
                        section (string),
                        type (string),
                        cardid (int),
                        deviceid (int)
                    },
                    ...
                }

        """
        # search for main sections
        results = self.find(r"(.*?)\s*{\s*(.*?)\s*}\s*", re.UNICODE | re.DOTALL)
        self.logger.debug("results: %s" % results)

        # first parse to identify sections and their content
        entries = {}
        default_card_id = None
        pcm_default_found = False
        pattern = r"(type\s+(.*)\s*)|(card\s+(\d))|(device\s+(\d))"
        for _, groups in results:
            # filter None values
            groups = list(filter(None, groups))
            self.logger.debug(groups)

            if len(groups) == 2:
                # prepare values
                section, content = groups
                section = section.strip()
                entry = {"section": section, "type": None, "cardid": None, "deviceid": None}

                # parse section  content
                sub_results = self.find_in_string(pattern, content, re.UNICODE | re.MULTILINE)
                for _, sub_groups in sub_results:
                    # filter None values
                    sub_groups = list(filter(None, sub_groups))
                    self.logger.debug("section:%s => %s" % (section, sub_groups))

                    if len(sub_groups) == 2:
                        if sub_groups[0].startswith("type"):
                            # type <string>
                            entry["type"] = sub_groups[1].strip()
                        elif sub_groups[0].startswith("card"):
                            # card <int>
                            try:
                                entry["cardid"] = int(sub_groups[1])
                            except:
                                self.logger.exception('Unable to get card id: "%s"' % sub_groups[1])
                        elif sub_groups[0].startswith("device"):
                            # device <int>
                            try:
                                entry["deviceid"] = int(sub_groups[1])
                            except:
                                self.logger.exception('Unable to get device id: "%s"' % sub_groups[1])

                # save entry
                entries[section] = entry

        return entries

    def get_configuration(self):
        """
        Return current configuration

        Returns:
            dict: current pcm configuration or None if pcm section not found::

                {
                    section (string),
                    type (string),
                    cardid (int),
                    deviceid (int)
                }

        """
        raw = self.get_raw_configuration()

        # return only pcm section
        if self.PCM_SECTION in raw.keys():
            return raw[self.PCM_SECTION]

        return None

    def set_default_device(self, card_id, device_id):
        """
        Set default card for both controller and playback
        Please be aware that no verification is done

        Args:
            card_id (int): card identifier as returned by get_configuration
            device_id (int): device identifier as returned by get_configuration

        Returns:
            bool: True if config saved successfully
        """
        # generate and write new content
        content = self.DEFAULT_CONF % {"card_id": card_id, "device_id": device_id}
        self.logger.debug("content=%s" % content)

        if not self._write(content):
            return False

        return True
