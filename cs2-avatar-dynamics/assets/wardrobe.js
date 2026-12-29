// One opt-in listen-server wardrobe. All joint solving stays in the model.
import { Instance, Console } from "cs_script/point_script";
const folder = "characters/models/example/";
const models = {
    Full: folder+"full.vmdl",
    Light: folder+"light.vmdl",
    Shirt: folder+"shirt.vmdl"
};
const known = Object.values(models);
const originals = new Map();
let requested = "Full";
let epoch = 0;
let cache;
function note(event, data = {}) {
    Console.Log("LOCAL_WARDROBE "+JSON.stringify({event,requested,time:Instance.GetGameTime(),...data}));
}
function single(){
    if(Instance.IsDedicatedServer() || Instance.GetMapName()!=="de_dust2")return;
    const all=Instance.GetAllPlayerControllers().filter(c=>c.IsValid() && c.IsConnected());
    if(all.length!==1)return;
    const c=all[0];
    if(c.GetPlayerSlot()!==0 || c.IsBot() || c.IsControllingBot())return;
    const p=c.GetPlayerPawn();
    if(p?.IsValid() && p.GetPlayerController()===c && [2,3].includes(p.GetTeamNumber()))return p;
}
function inspect(event){
    const p=single();
    if(!p){note("BLOCKED",{during:event});return}
    note(event,{team:p.GetTeamNumber(),alive:p.IsAlive(),path:p.GetModelName(),scale:p.GetModelScale(),
         correct:requested?models[requested]===p.GetModelName():originals.get(p.GetTeamNumber())===p.GetModelName(),
         active:p.GetActiveWeapon()?.GetClassName()});
}
async function update(source,delay){
    const id=++epoch;
    try{
        if(delay)await Instance.Delay(delay);
        if(id!==epoch)return;
        const p=single();
        if(!p?.IsAlive()){note("WAIT_PLAYER",{source});return}
        const team=p.GetTeamNumber();
        const old=p.GetModelName();
        const shared=old?.startsWith(folder);
        if(old && !shared && !old.includes("error.vmdl"))originals.set(team,old);
        if(!requested){
            if(shared && known.includes(old)){
                const prev=originals.get(team);
                if(!prev){note("RESTORE_ON_NEXT_SPAWN");return}
                p.SetModel(prev);
            }
            inspect("stopped");return;
        }
        cache??=Instance.Precache({resources:known});
        if(!cache){note("NO_PRECACHE");return}
        const handle=cache;
        for(let n=0;n<640&&!handle.IsLoadedForAll();n++){
            await Instance.Delay(0);
            if(id!==epoch)return;
        }
        if(id!==epoch||p!==single()||!p.IsAlive()||p.GetTeamNumber()!==team)return;
        if(!handle.IsLoadedForAll()||!handle.IsServerLoaded()||!handle.IsClientLoaded(0)){
            note("PRECACHE_FAILED");return;
        }
        const model=models[requested];
        if(p.GetModelName()!==model)p.SetModel(model);
        inspect("applied");
        await Instance.Delay(.85);
        if(id===epoch&&single()===p)inspect("verified");
    }catch(e){note("ERROR",{source,message:String(e)})}
}
Instance.OnActivate(()=>{note("start");void update("start",.35)});
Instance.OnPlayerActivate(({player})=>{
    if(player.GetPlayerSlot()===0&&!player.IsBot())void update("activate",.35);
});
Instance.OnPlayerReset(({player})=>{
    if(player.GetPlayerController()?.GetPlayerSlot()===0)void update("respawn",.35);
});
Instance.OnPlayerTeamChanged(({player})=>{
    if(player.GetPlayerController()?.GetPlayerSlot()===0)void update("team",.35);
});
Instance.OnPlayerKill(({player})=>{if(player===single())++epoch});
Instance.OnPlayerDisconnect(({playerSlot})=>{if(playerSlot===0){++epoch;originals.clear()}});
for(const name of Object.keys(models)){
    Instance.OnScriptInput(name,()=>{requested=name;void update("switch",0)});
}
Instance.OnScriptInput("Inspect",()=>inspect("inspect"));
Instance.OnScriptInput("Stop",()=>{requested="";void update("stop",0)});
