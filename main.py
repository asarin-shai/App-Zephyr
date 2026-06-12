"""Command line interface for the Zephyr BioHarness LSL integration."""

import logging
import datetime
import asyncio
import argparse
import configparser
import os

import pylsl

from core import BioHarness
from core.protocol import *

logger = logging.getLogger(__name__)


ENV_PREFIX = 'ZEPHYR_'
DEFAULT_CONFIG_PATH = os.path.expanduser('~/.config/zephyr-bioharness/config.ini')


def add_manufacturer(desc):
    """Add manufacturer into to a stream's desc"""
    acq = desc.append_child('acquisition')
    acq.append_child_value('manufacturer', 'Medtronic')
    acq.append_child_value('model', 'Zephyr BioHarness')


def _env(name):
    return f'{ENV_PREFIX}{name.upper()}'


def _load_config(path):
    config = configparser.ConfigParser()
    if path and os.path.exists(path):
        config.read(path)
    return config


def _resolve_option(args, config, key, *, cast=str):
    cli_value = getattr(args, key)
    if cli_value is not None:
        return cast(cli_value)
    env_value = os.getenv(_env(key))
    if env_value is not None:
        return cast(env_value)
    if config.has_option('zephyr', key):
        return cast(config.get('zephyr', key))
    return None


# noinspection PyUnusedLocal
async def enable_ecg(link, nameprefix, idprefix, **kwargs):
    """Enable the ECG data stream. This is the raw ECG waveform."""
    info = pylsl.StreamInfo(nameprefix+'ECG', 'ECG', 1,
                            nominal_srate=ECGWaveformMessage.srate,
                            source_id=idprefix+'-ECG')
    desc = info.desc()
    chn = desc.append_child('channels').append_child('channel')
    chn.append_child_value('label', 'ECG1')
    chn.append_child_value('type', 'ECG')
    chn.append_child_value('unit', 'millivolts')
    add_manufacturer(desc)
    outlet = pylsl.StreamOutlet(info)

    def on_ecg(msg):
        outlet.push_chunk([[v] for v in msg.waveform])

    await link.toggle_ecg(on_ecg)


# noinspection PyUnusedLocal
async def enable_respiration(link, nameprefix, idprefix, **kwargs):
    """Enable the respiration data stream. This is the raw respiration (chest
    expansion) waveform."""
    info = pylsl.StreamInfo(nameprefix+'Resp', 'Respiration', 1,
                            nominal_srate=BreathingWaveformMessage.srate,
                            source_id=idprefix+'-Resp')
    desc = info.desc()
    chn = desc.append_child('channels').append_child('channel')
    chn.append_child_value('label', 'Respiration')
    chn.append_child_value('type', 'EXG')
    chn.append_child_value('unit', 'unnormalized')
    add_manufacturer(desc)
    outlet = pylsl.StreamOutlet(info)

    def on_breathing(msg):
        outlet.push_chunk([[v] for v in msg.waveform])

    await link.toggle_breathing(on_breathing)


# noinspection PyUnusedLocal
async def enable_accel100mg(link, nameprefix, idprefix, **kwargs):
    """Enable the accelerometer data stream. This is a 3-channel stream in units
    of 1 g (earth gravity)."""
    info = pylsl.StreamInfo(nameprefix+'Accel100mg', 'Mocap', 3,
                            nominal_srate=Accelerometer100MgWaveformMessage.srate,
                            source_id=idprefix+'-Accel100mg')
    desc = info.desc()
    chns = desc.append_child('channels')
    for lab in ['X', 'Y', 'Z']:
        chn = chns.append_child('channel')
        chn.append_child_value('label', lab)
        chn.append_child_value('unit', 'g')
        chn.append_child_value('type', 'Acceleration' + lab)
    add_manufacturer(desc)
    outlet = pylsl.StreamOutlet(info)

    def on_accel100mg(msg):
        outlet.push_chunk([[x, y, z] for x, y, z in zip(msg.accel_x, msg.accel_y, msg.accel_z)])

    await link.toggle_accel100mg(on_accel100mg)


# noinspection PyUnusedLocal
async def enable_accel(link, nameprefix, idprefix, **kwargs):
    """Enable the regular accelerometer data stream. This is a 3-channel stream
    with slightly higher res than accel100mg (I believe around 2x), but """
    info = pylsl.StreamInfo(nameprefix+'Accel', 'Mocap', 3,
                            nominal_srate=AccelerometerWaveformMessage.srate,
                            source_id=idprefix+'-Accel')
    desc = info.desc()
    chns = desc.append_child('channels')
    for lab in ['X', 'Y', 'Z']:
        chn = chns.append_child('channel')
        chn.append_child_value('label', lab)
        chn.append_child_value('type', 'Acceleration' + lab)
        chn.append_child_value('unit', 'unnormalized')
    add_manufacturer(desc)
    outlet = pylsl.StreamOutlet(info)

    def on_accel(msg):
        outlet.push_chunk([[x, y, z] for x, y, z in zip(msg.accel_x, msg.accel_y, msg.accel_z)])

    await link.toggle_accel(on_accel)


# noinspection PyUnusedLocal
async def enable_rtor(link, nameprefix, idprefix, **kwargs):
    """Enable the RR interval data stream. This has the interval between the
    most recent two ECG R-waves, in ms (held constant until the next R-peak),
    and the sign of the reading alternates with each new R peak."""
    info = pylsl.StreamInfo(nameprefix+'RtoR', 'Misc', 1,
                            nominal_srate=RtoRMessage.srate,
                            source_id=idprefix+'-RtoR')
    desc = info.desc()
    chn = desc.append_child('channels').append_child('channel')
    chn.append_child_value('label', 'RtoR')
    chn.append_child_value('unit', 'milliseconds')
    chn.append_child_value('type', 'Misc')

    add_manufacturer(desc)
    outlet = pylsl.StreamOutlet(info)

    def on_rtor(msg):
        outlet.push_chunk([[v] for v in msg.waveform])

    await link.toggle_rtor(on_rtor)


async def enable_events(link, nameprefix, idprefix, **kwargs):
    """Enable the events data stream. This has a few system events like button
    pressed, battery low, worn status changed."""
    info = pylsl.StreamInfo(nameprefix+'Markers', 'Markers', 1,
                            nominal_srate=0,
                            channel_format=pylsl.cf_string,
                            source_id=idprefix+'-Markers')
    outlet = pylsl.StreamOutlet(info)

    def on_event(msg):
        if kwargs.get('localtime', '1') == '1':
            stamp = datetime.datetime.fromtimestamp(msg.stamp)
        else:
            stamp = datetime.datetime.utcfromtimestamp(msg.stamp)
        timestr = stamp.strftime('%Y-%m-%d %H:%M:%S')
        event_str = f'{msg.event_string}/{msg.event_data}@{timestr}'
        outlet.push_sample([event_str])
        logger.debug(f'event detected: {event_str}')

    await link.toggle_events(on_event)


# noinspection PyUnusedLocal
async def enable_summary(link, nameprefix, idprefix, **kwargs):
    """Enable the summary data stream. This has most of the derived data
    channels in it."""
    # we're delaying creation of these objects until we got data since we don't
    # know in advance if we're getting summary packet V2 or V3
    info, outlet = None, None

    def on_summary(msg):
        nonlocal info, outlet
        content = msg.as_dict()
        if info is None:
            info = pylsl.StreamInfo(nameprefix+'Summary', 'Misc', len(content),
                                    nominal_srate=1,
                                    channel_format=pylsl.cf_float32,
                                    source_id=idprefix+'-Summary')
            desc = info.desc()
            add_manufacturer(desc)
            chns = desc.append_child('channels')
            for key in content:
                chn = chns.append_child('channel')
                chn.append_child_value('label', key)
                unit = get_unit(key)
                if unit is not None:
                    chn.append_child_value('unit', unit)
            outlet = pylsl.StreamOutlet(info)
        outlet.push_sample(list(content.values()))

    await link.toggle_summary(on_summary)


# noinspection PyUnusedLocal
async def enable_general(link, nameprefix, idprefix, **kwargs):
    """Enable the general data stream. This has summary metrics, but fewer than
    the summary stream, plus a handful of less-useful channels."""
    # we're delaying creation of these objects until we got data since we're
    # deriving the channel count and channel labels from the data packet
    info, outlet = None, None

    def on_general(msg):
        nonlocal info, outlet
        content = msg.as_dict()
        if info is None:
            info = pylsl.StreamInfo(nameprefix+'General', 'Misc', len(content),
                                    nominal_srate=1,
                                    channel_format=pylsl.cf_float32,
                                    source_id=idprefix+'-General')
            desc = info.desc()
            add_manufacturer(desc)
            chns = desc.append_child('channels')
            for key in content:
                chn = chns.append_child('channel')
                chn.append_child_value('label', key)
                unit = get_unit(key)
                if unit is not None:
                    chn.append_child_value('unit', unit)
            outlet = pylsl.StreamOutlet(info)
        outlet.push_sample(list(content.values()))

    await link.toggle_general(on_general)


# map of functions that enable various streams and hook in the respective handlers
enablers = {
    'ecg': enable_ecg,
    'respiration': enable_respiration,
    'accel100mg': enable_accel100mg,
    'accel': enable_accel,
    'rtor': enable_rtor,
    'events': enable_events,
    'summary': enable_summary,
    'general': enable_general,
}

# our BioHarness link
link = None


async def init():
    global link
    try:
        # parse args
        p = argparse.ArgumentParser(
            description='Stream data from the Zephyr BioHarness.')
        p.add_argument('--config', default=None,
                       help='Config file path. Defaults to ~/.config/zephyr-bioharness/config.ini if present.')
        p.add_argument('--address', default=None,
                       help='Bluetooth MAC address of the device to use (autodiscover if not given).')
        p.add_argument('--port', default=None, type=int,
                       help='Bluetooth port of the device (rarely used).')
        p.add_argument('--stream', default=None,
                       help='Comma-separated list of data to stream (no spaces). Note that using unnecessary streams '
                            'will likely drain the battery faster.')
        p.add_argument('--loglevel', default=None, choices=['DEBUG', 'INFO', 'WARN', 'ERROR'],
                       help='Logging level (DEBUG, INFO, WARN, ERROR).')
        p.add_argument('--streamprefix', default=None,
                       help='Stream name prefix. This is pre-pended to the name of all LSL streams.')
        p.add_argument('--timeout', default=None, type=int,
                       help='Command timeout in seconds. Exits on timeout.')
        p.add_argument('--localtime', default=None, choices=['0', '1'],
                       help='Whether event time stamps are in local time (otherwise UTC is assumed).')
        args = p.parse_args()

        config_path = args.config or os.getenv(_env('config')) or DEFAULT_CONFIG_PATH
        config = _load_config(config_path)
        resolved = {
            'address': _resolve_option(args, config, 'address') or '',
            'port': _resolve_option(args, config, 'port', cast=int) or 1,
            'stream': _resolve_option(args, config, 'stream') or ','.join(enablers.keys()),
            'loglevel': _resolve_option(args, config, 'loglevel') or 'INFO',
            'streamprefix': _resolve_option(args, config, 'streamprefix') or 'Zephyr',
            'timeout': _resolve_option(args, config, 'timeout', cast=int) or 20,
            'localtime': _resolve_option(args, config, 'localtime') or '1',
        }

        # set up logging
        logging.basicConfig(level=logging.getLevelName(resolved['loglevel']),
                            format='%(asctime)s %(levelname)s: %(message)s')
        logger.info("starting up...")

        # sanity checking
        modalities = resolved['stream'].split(',')
        unknown = set(modalities) - set(enablers.keys())
        if unknown:
            raise ValueError(f"Unknown modalities to stream: {unknown}")

        # connect to bioharness
        link = BioHarness(resolved['address'], port=resolved['port'], timeout=resolved['timeout'])
        infos = await link.get_infos()
        info_str = '\n'.join([f' * {k}: {v}' for k, v in infos.items()])
        logger.info(f"Device info is:\n{info_str}")
        id_prefix = infos['serial']

        # enable various kinds of streams and install handlers
        logger.info("Enabling streams...")
        for mod in modalities:
            logger.info(f"  enabling {mod}...")
            enabler = enablers[mod]
            await enabler(link, nameprefix=resolved['streamprefix'],
                          idprefix=id_prefix, **resolved)

        logger.info('Now streaming...')

    except SystemExit:
        asyncio.get_event_loop().stop()
    except TimeoutError as e:
        logger.error(f"Operation timed out: {e}")
        asyncio.get_event_loop().stop()
    except Exception as e:
        logger.exception(e)
        asyncio.get_event_loop().stop()

if __name__ == "__main__":
    asyncio.ensure_future(init())
    loop = asyncio.get_event_loop()
    try:
        loop.run_forever()
    except KeyboardInterrupt:
        logger.info("Ctrl-C pressed.")
    finally:
        if link:
            # noinspection PyUnresolvedReferences
            link.shutdown()
        loop.close()
