#!/usr/bin/env python
# -*- coding: utf-8 -*-

import io
import logging
import os
import unittest
from pprint import pformat

from cleep.exception import CommandError, InvalidParameter, MissingParameter
from cleep.libs.configs.configtxt import ConfigTxt
from cleep.libs.internals.cleepfilesystem import CleepFilesystem
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TRACE, TestLib

LOG_LEVEL = get_log_level()


class ConfigtxtTests(unittest.TestCase):

    FILE_NAME = "config.txt"

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s %(levelname)s : %(message)s")

        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self.path = os.path.join(os.getcwd(), self.FILE_NAME)
        logging.debug('Using conf file "%s"' % self.path)

        # fake config file
        with io.open(self.FILE_NAME, "w") as fd:
            fd.write("""# For more options and information see 
# http://rpf.io/configtxtreadme
# Some settings may impact device functionality. See link above for details

# uncomment if you get no picture on HDMI for a default "safe" mode
#hdmi_safe=1

# uncomment this if your display has a black border of unused pixels visible
# and your display can output without overscan
#disable_overscan=1

# uncomment the following to adjust overscan. Use positive numbers if conso
# goes off screen, and negative if there is too much border
# goes off screen, and negative if there is too much border
#overscan_left=16
#overscan_right=16
#overscan_top=16
#overscan_bottom=16

# uncomment to force a console size. By default it will be display's size minus
# overscan.
#framebuffer_width=1280
#framebuffer_height=720

# uncomment if hdmi display is not detected and composite is being output
#hdmi_force_hotplug=1
# uncomment to force a specific HDMI mode (this will force VGA)
#hdmi_group=1
#hdmi_mode=1

# uncomment to force a HDMI mode rather than DVI. This can make audio work in
# DMT (computer monitor) modes
#hdmi_drive=2

# uncomment to increase signal to HDMI, if you have interference, blanking, or
# no display
#config_hdmi_boost=4

# uncomment for composite PAL 
#sdtv_mode=2

#uncomment to overclock the arm. 700 MHz is the default.
#arm_freq=800

# Uncomment some or all of these to enable the optional hardware interfaces
#dtparam=i2c_arm=on
#dtparam=i2s=on
#dtparam=spi=on

# Uncomment this to enable the lirc-rpi module
#dtoverlay=lirc-rpi

# Additional overlays and parameters are documented /boot/overlays/README

# Enable audio (loads snd_bcm2835)
dtparam=audio=on

# Enable 1wire
#dtoverlay=w1-gpio""")

        c = ConfigTxt
        c.CONF = "config.txt"
        self.c = c(self.fs, backup=False)

    def tearDown(self):
        if os.path.exists(self.FILE_NAME):
            os.remove(self.FILE_NAME)

    def __find_key(self, key, results):
        for k, v in results:
            if key == k:
                return True
        return False

    def test_remove_dtoverlays(self):
        results = self.c.find(r"(#?)%s=(.*?)(\s|\Z)" % self.c.KEY_DTOVERLAY)  # , re.UNICODE | re.MULTILINE | re.DOTALL)
        logging.debug(results)
        self.assertTrue(self.__find_key("#dtoverlay=lirc-rpi", results))
        self.assertTrue(self.__find_key("#dtoverlay=w1-gpio", results))
        self.assertTrue(self.c.remove_lines(["#dtoverlay=w1-gpio"]))
        self.assertTrue(self.c.remove_lines(["#dtoverlay=lirc-rpi"]))

        results = self.c.find(r"(#?)%s=(.*?)(\s|\Z)" % self.c.KEY_DTOVERLAY)
        self.assertFalse(self.__find_key("#dtoverlay=lirc-rpi", results))
        self.assertFalse(self.__find_key("#dtoverlay=w1-gpio", results))

    def test_add_dtoverlays(self):
        self.assertTrue(self.c.remove_lines(["#dtoverlay=w1-gpio", "#dtoverlay=lirc-rpi"]))
        results = self.c.find(r"(#?)%s=(.*?)(\s|\Z)" % self.c.KEY_DTOVERLAY)
        self.assertFalse(self.__find_key("#dtoverlay=lirc-rpi", results))
        self.assertFalse(self.__find_key("#dtoverlay=w1-gpio", results))

        self.assertTrue(self.c.add_lines(["dtoverlay=w1-gpio", "dtoverlay=lirc-rpi"]))
        results = self.c.find(r"(#?)%s=(.*?)(\s|\Z)" % self.c.KEY_DTOVERLAY)
        self.assertFalse(self.__find_key("#dtoverlay=lirc-rpi", results))
        self.assertFalse(self.__find_key("#dtoverlay=w1-gpio", results))

    def test_enable_disable_onewire(self):
        self.assertFalse(self.c.is_onewire_enabled())
        self.assertTrue(self.c.enable_onewire())
        self.assertTrue(self.c.enable_onewire())
        self.assertTrue(self.c.is_onewire_enabled())
        self.assertTrue(self.c.disable_onewire())
        self.assertFalse(self.c.is_onewire_enabled())

    def test_enable_disable_lirc(self):
        self.assertFalse(self.c.is_lirc_enabled())
        self.assertTrue(self.c.enable_lirc())
        self.assertTrue(self.c.is_lirc_enabled())
        self.assertTrue(self.c.disable_lirc())
        self.assertTrue(self.c.disable_lirc())
        self.assertFalse(self.c.is_lirc_enabled())

    def test_dtparam_without_value(self):
        self.assertFalse(self.c._ConfigTxt__is_dtparam_enabled("custom", None))
        self.assertTrue(self.c._ConfigTxt__enable_dtparam("custom", None))
        self.assertTrue(self.c._ConfigTxt__is_dtparam_enabled("custom", None))
        self.assertTrue(self.c._ConfigTxt__enable_dtparam("custom", None, True))
        self.assertFalse(self.c._ConfigTxt__is_dtparam_enabled("custom", None))

    def test_spi(self):
        self.assertFalse(self.c.is_spi_enabled())
        self.assertTrue(self.c.enable_spi())
        self.assertTrue(self.c.is_spi_enabled())
        self.assertTrue(self.c.disable_spi())
        self.assertTrue(self.c.disable_spi())
        self.assertFalse(self.c.is_spi_enabled())

    def test_i2c(self):
        self.assertFalse(self.c.is_i2c_enabled())
        self.assertTrue(self.c.enable_i2c())
        self.assertTrue(self.c.enable_i2c())
        self.assertTrue(self.c.is_i2c_enabled())
        self.assertTrue(self.c.disable_i2c())
        self.assertFalse(self.c.is_i2c_enabled())

    def test_i2s(self):
        self.assertFalse(self.c.is_i2s_enabled())
        self.assertTrue(self.c.enable_i2s())
        self.assertTrue(self.c.enable_i2s())
        self.assertTrue(self.c.is_i2s_enabled())
        self.assertTrue(self.c.disable_i2s())
        self.assertFalse(self.c.is_i2s_enabled())

    def test_i2s_mmap(self):
        self.assertFalse(self.c.is_i2s_mmap_enabled())
        self.assertTrue(self.c.enable_i2s_mmap())
        self.assertTrue(self.c.enable_i2s_mmap())
        self.assertTrue(self.c.is_i2s_mmap_enabled())
        self.assertTrue(self.c.disable_i2s_mmap())
        self.assertFalse(self.c.is_i2s_mmap_enabled())

    def test_add_line_beginning(self):
        self.assertTrue(self.c.add_lines(["#test"], False))
        content = self.c.get_content()
        self.assertTrue(content[0] == "#test\n")

    def test_is_audio_enabled(self):
        self.assertTrue(self.c.is_audio_enabled())
        self.assertTrue(self.c.disable_audio())
        self.assertFalse(self.c.is_audio_enabled())
        self.assertTrue(self.c.enable_audio())
        self.assertTrue(self.c.disable_audio())


class ConfigtxtTestsIncompleteConf(unittest.TestCase):

    FILE_NAME = "config.txt"

    def setUp(self):
        TestLib()
        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self.path = os.path.join(os.getcwd(), self.FILE_NAME)
        logging.debug('Using conf file "%s"' % self.path)

        # fake config file
        with io.open(self.FILE_NAME, "w") as fd:
            fd.write("""# For more options and information see 
# http://rpf.io/configtxtreadme
# Some settings may impact device functionality. See link above for details

# uncomment if you get no picture on HDMI for a default "safe" mode
#hdmi_safe=1

# uncomment this if your display has a black border of unused pixels visible
# and your display can output without overscan
#disable_overscan=1

# uncomment the following to adjust overscan. Use positive numbers if conso
# goes off screen, and negative if there is too much border
# goes off screen, and negative if there is too much border
#overscan_left=16
#overscan_right=16
#overscan_top=16
#overscan_bottom=16

# uncomment to force a console size. By default it will be display's size minus
# overscan.
#framebuffer_width=1280
#framebuffer_height=720

# uncomment if hdmi display is not detected and composite is being output
#hdmi_force_hotplug=1
# uncomment to force a specific HDMI mode (this will force VGA)
#hdmi_group=1
#hdmi_mode=1

# uncomment to force a HDMI mode rather than DVI. This can make audio work in
# DMT (computer monitor) modes
#hdmi_drive=2

# uncomment to increase signal to HDMI, if you have interference, blanking, or
# no display
#config_hdmi_boost=4

# uncomment for composite PAL 
#sdtv_mode=2

#uncomment to overclock the arm. 700 MHz is the default.
#arm_freq=800

# Uncomment some or all of these to enable the optional hardware interfaces
#dtparam=i2c_arm=on
#dtparam=i2s=on

# Uncomment this to enable the lirc-rpi module
#dtoverlay=lirc-rpi

# Additional overlays and parameters are documented /boot/overlays/README

# Enable audio (loads snd_bcm2835)
dtparam=audio=on
""")

        c = ConfigTxt
        c.CONF = "config.txt"
        self.c = c(self.fs, backup=False)

    def tearDown(self):
        if os.path.exists(self.FILE_NAME):
            os.remove(self.FILE_NAME)

    def test_spi(self):
        self.assertTrue(self.c.disable_spi())
        self.assertFalse(self.c.is_spi_enabled())
        self.assertTrue(self.c.enable_spi())
        self.assertTrue(self.c.is_spi_enabled())
        self.assertTrue(self.c.disable_spi())
        self.assertFalse(self.c.is_spi_enabled())

    def test_enable_disable_onewire(self):
        self.assertTrue(self.c.disable_onewire())
        self.assertFalse(self.c.is_onewire_enabled())
        self.assertTrue(self.c.enable_onewire())
        self.assertTrue(self.c.enable_onewire())
        self.assertTrue(self.c.is_onewire_enabled())
        self.assertTrue(self.c.disable_onewire())
        self.assertFalse(self.c.is_onewire_enabled())
