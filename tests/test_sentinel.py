import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from google.protobuf.json_format import ParseDict
import grpc
from betty.config import load_settings, app_path
from betty.connection import TelemetryConnection
from betty.controller import Controller, demo_frame, scrub_frame
from betty.profiles import prepare
from betty.sound import FakePlayer, check_sounds
from betty.state import GameState


class TestOfficialProtocol(unittest.TestCase):
    def setUp(self):
        self.settings,self.fields,self.schema=prepare(load_settings(),'5.0')
    def test_map_and_audio(self):
        for name,spec in self.fields.items(): self.assertTrue(self.schema.has_path(spec['path']),name)
        self.assertEqual(check_sounds(app_path('sounds'),self.settings),[])
        self.assertFalse(self.settings['alerts']['lock']['enabled'])
    def test_optional_presence(self):
        state=GameState(self.fields,schema=self.schema)
        state.update({'vehicle':{'state':{'flight':{'instruments':{}},'class_name':'x'}}},1)
        self.assertIsNone(state.get('quantum_fuel'));self.assertIsNone(state.get('hull_health'));self.assertIsNone(state.get('shield_level'))
    def test_real_grpc_stream_and_bearer_auth(self):
        got=[]
        def stream(request,ctx):
            md=dict(ctx.invocation_metadata());got.append(md.get('authorization'))
            if md.get('authorization')!='Bearer test-token': ctx.abort(grpc.StatusCode.UNAUTHENTICATED,'bad')
            for i in range(10):
                yield ParseDict(demo_frame(9),self.schema.Response())
                time.sleep(.025)
        server=grpc.server(ThreadPoolExecutor(max_workers=2));server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler('sc.game.telemetry.v1.GameTelemetryService',{'TelemetryStream':grpc.unary_stream_rpc_method_handler(stream,request_deserializer=self.schema.Request.FromString,response_serializer=self.schema.Response.SerializeToString)}),));port=server.add_insecure_port('127.0.0.1:0');server.start()
        good=TelemetryConnection(self.schema,port=port,passphrase='test-token',require_auth=True).start()
        bad=TelemetryConnection(self.schema,port=port,passphrase='wrong',require_auth=True).start()
        try:
            item=good.get(5);self.assertIsNotNone(item);self.assertEqual(item[1]['vehicle']['state']['annunciators']['misl'],'ANNUNCIATOR_STATE_MAJOR_FLASHING')
            deadline=time.time()+5
            while bad.status!='AUTH REQUIRED' and time.time()<deadline: time.sleep(.05)
            self.assertEqual(bad.status,'AUTH REQUIRED');self.assertIn('Bearer test-token',got);self.assertIn('Bearer wrong',got)
        finally:good.stop();bad.stop();server.stop(0).wait(2)
    def test_explicit_zero_fuel_on_5_profile(self):
        from betty.rules import bingo_quantum, bingo_fuel
        s=GameState(self.fields,schema=self.schema);s.full_frame=True
        f=demo_frame(0);ins=f['vehicle']['state']['flight']['instruments'];ins['quantum_fuel']=0;ins['hydrogen_fuel']=0
        s.update(f,1);self.assertTrue(bingo_quantum(s,{'below_percent':20},{}).active);self.assertTrue(bingo_fuel(s,{'below_percent':20},{}).active)
        del ins['quantum_fuel'];s.update(f,2);self.assertFalse(bingo_quantum(s,{'below_percent':20},{}).active)

    def test_requires_auth(self):
        with self.assertRaises(ValueError):TelemetryConnection(self.schema,require_auth=True)
    def test_demo_real_engine_and_silence_on_stop(self):
        p=FakePlayer();c=Controller(player=p);c.start_demo(now=100)
        for i in range(750):c.poll(100+i*.05)
        names={a for _,kind,a in p.calls if kind in ('play','loop')}
        self.assertIn('missile',names);self.assertIn('chaff',names);self.assertIn('bingo_fuel',names);self.assertIn('pull_up',names);self.assertNotIn('lock',names)
        c.stop();self.assertIsNone(p.loop_name);self.assertEqual(c.engine.active_alerts(),[])
    def test_record_redaction(self):
        f=demo_frame(0);f['actor']['state'].update(player_name='player',uec_balance='2',location={'x':1},tracked_contract={'x':1});f['vehicle']['state']['quantum_travel']={'state':'OFF','destination':{'display_name':'location'}}
        result=str(scrub_frame(f));self.assertNotIn('player_name',result);self.assertNotIn('uec_balance',result);self.assertNotIn('destination',result);self.assertNotIn('tracked_contract',result)
    def test_frame_absence_immediately_clears_vehicle(self):
        s=GameState(self.fields,schema=self.schema);s.full_frame=True;s.update(demo_frame(9),1);self.assertIsNotNone(s.get('ship_model'));s.update({'actor':{'state':{'locomotion':'ACTOR_LOCOMOTION_STATE_ON_FOOT'}}},1.05);self.assertIsNone(s.get('ship_model'));self.assertIsNone(s.get('missile_light'))

if __name__=='__main__':unittest.main()
