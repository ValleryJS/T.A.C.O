import unittest, time, tempfile
from pathlib import Path
from unittest.mock import Mock,patch
from betty.dashboard import snapshot, Pilot, gauge
from betty.vehicle_schematic import project
from betty.controller import Controller,scrub_frame,demo_frame
from betty.sound import FakePlayer
from betty import config
from betty.schema import load_schema
from betty.connection import frame_to_dict


class DashboardTests(unittest.TestCase):
    def test_real_descriptor_vitals_vehicle_and_privacy(self):
        schema=load_schema(config.app_path('schema','sc_telemetry_5.0.desc'))
        p=schema.Response();p.game.state='GAME_STATE_IN_GAME'
        p.actor.state.player_name='Synthetic pilot'
        for name,current,maximum in [('health',87,100),('hunger',45,100),('thirst',0,100),('oxygen',99,100)]:
            v=getattr(p.actor.vitals,name);v.current=current;v.max=maximum
        p.actor.vitals.heart_rate=83
        p.vehicle.state.name='Synthetic rover';p.vehicle.state.type='VEHICLE_TYPE_GROUND'
        f=frame_to_dict(p);d=snapshot(f)
        self.assertEqual((d.name,d.health,d.food,d.water,d.oxygen,d.heart,d.kind),('Synthetic pilot',.87,.45,0.,.99,83.,'GROUND'))
        self.assertNotIn('Synthetic pilot',str(scrub_frame(f)))
        self.assertNotIn('hunger',str(scrub_frame(f)))
        self.assertNotIn('thirst',str(scrub_frame(f)))
        self.assertFalse(schema.has_path('actor.vitals.stamina'))
        p.game.state='GAME_STATE_LOADING'
        self.assertEqual(snapshot(frame_to_dict(p)),Pilot())
    def test_missing_invalid_gauge_does_not_read_zero(self):
        for v in (None,{}, {'current':0,'max':0},{'current':100,'max':0},{'current':float('nan'),'max':100},{'current':101,'max':100}):
            self.assertIsNone(gauge(v))
        self.assertEqual(gauge({'current':0,'max':100}),0)
    def test_original_schematics_are_distinct_and_bounded(self):
        shapes=[project(k,False,200,132) for k in ('SPACESHIP','GROUND','GRAVLEV','BOAT')]
        self.assertTrue(all(shapes))
        self.assertEqual(len({str(s) for s in shapes}),4)
        self.assertEqual(project('UNSPECIFIED',False,200,132),[])
        for model in shapes:
            for coords,_ in model:
                self.assertTrue(all(0<=v<=(200 if i%2==0 else 132) for i,v in enumerate(coords)))
    def test_simulation_and_disconnect_reset_private_fields(self):
        with tempfile.TemporaryDirectory() as d:
            c=Controller(player=FakePlayer(),preferences_path=Path(d)/'prefs.json')
            try:
                c.mode='Live';c.conn=Mock(status='CONNECTED')
                f=demo_frame(0);c.conn.get.side_effect=[(100,f),None]
                c.poll(100);self.assertEqual(c.pilot.name,'Simulation Pilot')
                c.conn.get.side_effect=[None];c.poll(104)
                self.assertEqual(c.pilot,Pilot())
                c.stop();self.assertEqual(c.pilot,Pilot())
            finally:c.close()


    def test_new_ground_vehicle_identity_and_seated_without_vehicle(self):
        from betty.dashboard import vehicle_diagnostics
        schema=load_schema(config.app_path('schema','sc_telemetry_5.0.desc'))
        p=schema.Response();p.game.state='GAME_STATE_IN_GAME'
        p.actor.state.crew_role='ACTOR_CREW_ROLE_PILOT'
        p.actor.state.seat_name='Seat_Driver'
        p.actor.state.player_name='Private Pilot'
        f=frame_to_dict(p);d=snapshot(f)
        self.assertTrue(d.seated);self.assertFalse(d.vehicle);self.assertFalse(d.model)
        diag=vehicle_diagnostics(f);self.assertFalse(diag['vehicle_section_present'])
        self.assertEqual(diag['seat_name'],'Seat_Driver');self.assertNotIn('Private Pilot',str(diag))
        for name,expected in [('Anvil Auxilia','Anvil HM6 Auxilia'),('Greycat MFC','Greycat MFC'),('MISC RAPTOR','MISC R.A.P.T.O.R.')]:
            with self.subTest(name=name):
                p.vehicle.state.name=name
                d=snapshot(frame_to_dict(p))
                self.assertEqual(d.vehicle,expected);self.assertEqual(d.kind,'GROUND');self.assertTrue(d.seated)
        p.ClearField('vehicle')
        p.actor.state.locomotion='ACTOR_LOCOMOTION_STATE_ON_FOOT'
        self.assertFalse(snapshot(frame_to_dict(p)).seated)

    def test_ground_classification_aliases_do_not_require_updated_custom_settings(self):
        from betty.ships import ShipClasses
        from betty.vehicle_identity import NEW_GROUND_VEHICLES
        ships=ShipClasses({}, {'default':'medium'}, [])
        for canonical,aliases in NEW_GROUND_VEHICLES.items():
            for model in (canonical,*aliases):
                with self.subTest(model=model):
                    info=ships.info(model);self.assertTrue(info['ground_vehicle']);self.assertTrue(info['no_ground_alerts'])
        self.assertFalse(ships.info('ANVL_Auxilia_UnknownVariant')['ground_vehicle'])
