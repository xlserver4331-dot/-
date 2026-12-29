/* Test the event and precache logic in the shipped template with mock pawns.
   This exercise does not load any engine or make a network connection. */
'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const path = require('node:path');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../assets/wardrobe.js'), 'utf8');
const statement = 'import { Instance, Console } from "cs_script/point_script";';
assert(source.includes(statement));
const script = new vm.Script(source.replace(statement, ''));
const tick = () => new Promise(resolve => setImmediate(resolve));
function fixture() {
    const callbacks = {};
    const events = [];
    const calls = [];
    const state = {dedicated:false,map:'de_dust2',slot:0,bot:false,controlBot:false,
                   connected:true,count:1,ready:true,server:true,client:true,team:3,alive:true};
    const gate = [];
    const controller = {
        IsValid:()=>true, IsConnected:()=>state.connected, GetPlayerSlot:()=>state.slot,
        IsBot:()=>state.bot, IsControllingBot:()=>state.controlBot, GetPlayerPawn:()=>state.pawn
    };
    function spawn(name='agents/default.vmdl') {
        const player = {
            IsValid:()=>true, GetPlayerController:()=>controller, GetTeamNumber:()=>state.team,
            IsAlive:()=>state.alive, GetModelName:()=>name, GetModelScale:()=>1,
            GetActiveWeapon:()=>undefined, SetModel:p=>{calls.push(p);name=p}
        };
        state.pawn=player;
        return player;
    }
    spawn();
    const Instance = {
        IsDedicatedServer:()=>state.dedicated, GetMapName:()=>state.map, GetGameTime:()=>1,
        GetAllPlayerControllers:()=>Array(state.count).fill(controller),
        Delay:()=>state.hold?new Promise(r=>gate.push(r)):Promise.resolve(),
        Precache:({resources})=>{
            assert.equal(resources.length,3);
            return {IsLoadedForAll:()=>state.ready,IsServerLoaded:()=>state.server,
                    IsClientLoaded:slot=>slot===0&&state.client};
        },
        OnScriptInput:(name,fn)=>{callbacks[name]=fn}
    };
    for(const k of ['Activate','PlayerActivate','PlayerReset','PlayerTeamChanged','PlayerKill','PlayerDisconnect']){
        Instance['On'+k]=fn=>{callbacks[k]=fn};
    }
    const Console={Log:s=>events.push(JSON.parse(s.slice(s.indexOf('{'))))};
    script.runInNewContext({Instance,Console});
    return {state,callbacks,events,calls,spawn,release:()=>{
        state.hold=false;
        for(const fn of gate.splice(0))fn();
    }};
}
test('apply, switch, reapply after reset, restore original',async()=>{
    const {state,callbacks:f,events,calls,spawn}=fixture();
    f.Activate();await tick();
    assert.match(calls.at(-1),/full\.vmdl$/);
    f.Light();await tick();
    assert.match(calls.at(-1),/light\.vmdl$/);
    state.alive=false;f.PlayerKill({player:state.pawn});f.Shirt();await tick();
    assert.equal(calls.length,2);
    state.alive=true;f.PlayerReset({player:spawn()});await tick();
    assert.match(calls.at(-1),/shirt\.vmdl$/);
    f.Inspect();assert.equal(events.at(-1).correct,true);
    f.Stop();await tick();
    assert.equal(calls.at(-1),'agents/default.vmdl');
    assert(!events.some(x=>x.event==='ERROR'));
});
test('skip unsuitable sessions and unloaded resources',async()=>{
    for(const patch of [{dedicated:true},{map:'other'},{count:2},{slot:1},{count:0},{bot:true},
                         {controlBot:true},{team:1},{alive:false},{server:false},{client:false},
                         {connected:false},{ready:false}]){
        const t=fixture();Object.assign(t.state,patch);
        t.callbacks.Activate();await tick();
        assert.equal(t.calls.length,0,JSON.stringify(patch));
        assert(!t.events.some(x=>x.event==='ERROR'));
    }
});
test('unloaded precache and stale pawn cannot apply',async()=>{
    for(const abandon of [t=>t.spawn(),t=>{t.state.team=2},t=>{t.state.count=2},
                         t=>t.callbacks.PlayerDisconnect({playerSlot:0}),
                         t=>t.callbacks.PlayerKill({player:t.state.pawn})]){
        const t=fixture();Object.assign(t.state,{hold:true,ready:false});
        t.callbacks.Light();
        abandon(t);t.state.ready=true;t.release();await tick();
        assert.deepEqual(t.calls,[]);
    }
});
test('last switch wins during precache',async()=>{
    const t=fixture();Object.assign(t.state,{hold:true,ready:false});
    t.callbacks.Light();t.callbacks.Shirt();
    t.state.ready=true;t.release();await tick();
    assert.equal(t.calls.length,1);
    assert.match(t.calls[0],/shirt\.vmdl$/);
});
test('separate originals after changing team',async()=>{
    const {callbacks:f,spawn,calls,state}=fixture();
    f.Full();await tick();
    state.team=2;f.PlayerTeamChanged({player:spawn('agents/other.vmdl')});await tick();
    f.Stop();await tick();
    assert.equal(calls.at(-1),'agents/other.vmdl');
    state.team=3;f.PlayerTeamChanged({player:spawn('characters/models/example/full.vmdl')});await tick();
    assert.equal(calls.at(-1),'agents/default.vmdl');
});
