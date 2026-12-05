let sceneViewer, sceneViewerPromise;
const sceneCache = new Map();
const pendingScenes = new Map();
window.treeSceneLoaded = (id, data) => {
  sceneCache.set(id, data);
  pendingScenes.get(id)?.resolve(data);
  pendingScenes.delete(id);
};
async function loadScene(row) {
  if (sceneCache.has(row.id)) return sceneCache.get(row.id);
  const path = audit.scenes?.[row.id];
  if (pendingScenes.has(row.id)) return pendingScenes.get(row.id).promise;
  if (!path) throw Error('No exported geometry for this case.');
  let resolveScene, rejectScene;
  const promise = new Promise((resolve,reject) => {resolveScene=resolve;rejectScene=reject;});
  pendingScenes.set(row.id, {promise,resolve:resolveScene});
  const script = document.createElement('script'); script.src = path;
  script.onerror = () => {pendingScenes.delete(row.id);rejectScene(Error('Could not open ' + path + '. Keep the scenes folder beside review.html.'));};
  document.head.append(script);
  return promise;
}
async function paintScene() {
  const row = active();
  if (!row) return;
  if(sceneViewer?.id===row.id){sceneViewer.refreshAction();return;}
  $('scene-status').textContent = 'Opening the audit geometry…';
  try {
    const data = await loadScene(row);
    if (active()?.id !== row.id) return;
    if (!sceneViewer) sceneViewer = await (sceneViewerPromise ||= createSceneViewer());
    if (active()?.id !== row.id) return;
    sceneViewer.show(data);
    let simplified=0;$('scene-notes').replaceChildren();
    for(const note of data.notes || []) {
      const cap=note.match(/capped (\d+) triangles to (\d+)/);if(cap)simplified++;
      const tr=document.createElement('tr');
      for(const text of [note.split(' ')[0],note.match(/(\S+\.nif)/)?.[1]||note,cap?cap[2]+' of '+cap[1]:'']) {const cell=document.createElement('td');cell.textContent=text;tr.append(cell);}
      $('scene-notes').append(tr);
    }
    $('scene-status').textContent=simplified+' geometry parts simplified for display; grey objects are context, not measured.';
  } catch(error) { $('scene-status').textContent = error.message; }
}
async function createSceneViewer() {
  const source = atob(audit.three || '');
  if (!source) throw Error('The pinned three.js build has not been included. Regenerate this page.');
  const url = URL.createObjectURL(new Blob([source], {type:'text/javascript'}));
  let THREE, OrbitControls;
  const controlsSource=atob(audit.orbit || '').replace(/from ['"]three['"]/, "from '" + url + "'");
  const controlsUrl=URL.createObjectURL(new Blob([controlsSource],{type:'text/javascript'}));
  try {THREE=await import(url);({OrbitControls}=await import(controlsUrl));}
  finally {URL.revokeObjectURL(url);URL.revokeObjectURL(controlsUrl);}
  const host = $('scene-canvas'), renderer = new THREE.WebGLRenderer({antialias:true,alpha:false});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2)); renderer.setClearColor(0x101b20); host.append(renderer.domElement);
  renderer.domElement.setAttribute('aria-label','Interactive tree geometry. Drag to orbit, right-drag or shift-drag to pan, wheel to zoom.');
  renderer.domElement.tabIndex=0;
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(45,1,1,100000);
  camera.up.set(0,0,1);
  const controls=new OrbitControls(camera,renderer.domElement);
  controls.minDistance=30;controls.maxDistance=30000;
  controls.addEventListener('change',()=>renderer.render(scene,camera));
  controls.listenToKeyEvents(renderer.domElement);
  scene.add(new THREE.HemisphereLight(0xffffff,0x778899,2.4));
  const sun = new THREE.DirectionalLight(0xffffff,2);sun.position.set(1,-2,4);scene.add(sun);
  const root = new THREE.Group();scene.add(root);
  const groups = {}, target = controls.target;
  let distance=1000, initial, currentData;
  function draw() {renderer.render(scene,camera);}
  function placeCamera() {
    camera.position.set(target.x+distance*Math.sin(1.1)*Math.sin(.65),target.y-distance*Math.sin(1.1)*Math.cos(.65),target.z+distance*Math.cos(1.1));
    controls.update();draw();
  }
  function resize() {const width=host.clientWidth,height=host.clientHeight;if(!width||!height)return;renderer.setSize(width,height);camera.aspect=width/height;camera.updateProjectionMatrix();draw();}
  new ResizeObserver(resize).observe(host);
  function mesh(part,color,opacity=1) {
    if (!part?.positions?.length) return null;
    const geometry = new THREE.BufferGeometry(); geometry.setAttribute('position',new THREE.Float32BufferAttribute(part.positions,3));
    if (part.indices?.length) geometry.setIndex(part.indices);
    geometry.computeVertexNormals();
    const material = new THREE.MeshStandardMaterial({color,side:THREE.DoubleSide,transparent:opacity<1,opacity,roughness:1,depthWrite:opacity===1});
    return new THREE.Mesh(geometry,material);
  }
  function add(part,name,color,opacity=1) {
    const object=mesh(part,color,opacity);if(!object)return;
    groups[name] ||= new THREE.Group();if(!groups[name].parent)root.add(groups[name]);groups[name].add(object);
  }
  function reset() {if(!initial)return;target.copy(initial.target);distance=initial.distance;placeCamera();}
  function proposal() {
    const enabled=$('show-fix').checked, row=active(), action=row && chosen(row);
    const kind=action==='pending'?(row && primaryAction(row)):action, fix={...currentData?.fix,kind};
    $('fix-preview-label').textContent=kind==='navcut'?'Preview navcut box (object stays)':kind==='disable'?'Preview disable (ghost object)':kind==='move'?'Move intent (no computed position)':'Preview fix';
    $('scene-fix-note').textContent=kind==='move'?'Move is recorded intent only. No destination has been computed and the builder will refuse it.':kind==='navcut'?'The yellow box is a schematic walking obstacle. The object stays.':kind==='disable'?'The ghost shows the object that this action disables.':'No change is selected.';
    for (const name of ['tree','canopy']) groups[name]?.traverse(object => {
      if (!object.isMesh) return;
      const ghost = enabled && fix?.kind === 'disable';
      object.material.transparent = ghost || name === 'canopy';
      object.material.opacity = ghost ? .18 : (name === 'canopy' ? .45 : 1);
      object.material.depthWrite = !object.material.transparent;
    });
    if (groups.proposal) groups.proposal.visible=enabled&&kind==='navcut';
    draw();
  }
  function show(data) {
    for (const child of [...root.children]) {child.traverse(object=>{object.geometry?.dispose();if(object.material)object.material.dispose();});root.remove(child);}
    for (const name of Object.keys(groups)) delete groups[name];
    currentData=data;controller.id=data.id;
    add(data.tree,'tree',0xd69d59);add(data.canopy,'canopy',0x76bb64,.45);add(data.terrain,'terrain',0x887661);
    const colours={road:0x9badbc,rock:0xb5a5cb,building:0xbac3cf,door:0xe6b76e,other:0xb8a6ba};
    for (const object of data.objects || []) add(object,'objects',object.audited === false ? 0x687078 : (colours[object.kind]||colours.other));
    add(data.navmesh,'navmesh',0x39bedd,.55);
    for(const point of data.contact || []) {const sphere=new THREE.Mesh(new THREE.SphereGeometry(12,12,8),new THREE.MeshBasicMaterial({color:0xff665c,depthTest:false}));sphere.position.fromArray(point);sphere.renderOrder=10;groups.contact ||= new THREE.Group();groups.contact.add(sphere);}
    if(groups.contact)root.add(groups.contact);
    for (const marker of data.markers || []) {
      const colour = marker.kind === 'terrain' ? 0x80c9ff : marker.kind === 'contact' ? 0xff665c : 0xffdf7e;
      const dot = new THREE.Mesh(new THREE.SphereGeometry(10,10,8), new THREE.MeshBasicMaterial({color:colour,depthTest:false}));
      dot.position.fromArray(marker.position);dot.renderOrder=9;root.add(dot);
    }
    const rootMarker = data.markers?.find(marker => marker.kind === 'root');
    const groundMarker = data.markers?.find(marker => marker.kind === 'terrain');
    let gapLabel = '';
    if (rootMarker && groundMarker) {
      const points = [rootMarker,groundMarker].map(marker => new THREE.Vector3().fromArray(marker.position));
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), new THREE.LineBasicMaterial({color:0xffdf7e,depthTest:false}));
      line.renderOrder=9;root.add(line);
      gapLabel = 'Root-to-ground distance: ' + Math.round(points[0].distanceTo(points[1])) + ' game units. Ground and root positions are estimates.';
    } else if (data.markers?.some(marker => marker.kind === 'footprint')) {
      gapLabel = 'Yellow marker is the estimated trunk footprint on the walking mesh, not a measured intersection.';
    }
    const treeBox=new THREE.Box3(); if(groups.tree)treeBox.expandByObject(groups.tree);if(groups.canopy)treeBox.expandByObject(groups.canopy);
    if(treeBox.isEmpty())treeBox.setFromObject(root);
    treeBox.getCenter(target);
    const size=treeBox.getSize(new THREE.Vector3());
    const halfFov=Math.min(camera.fov*Math.PI/360,Math.atan(Math.tan(camera.fov*Math.PI/360)*Math.max(camera.aspect,.1)));
    distance=Math.max(size.length()/2/Math.sin(halfFov)*1.1,700);
    initial={target:target.clone(),distance};
    if(audit.allowed.navcut.includes(active().tree)) {
      const geometry=new THREE.CylinderGeometry(32,32,Math.max(128,size.z),24,1,true);geometry.rotateX(Math.PI/2);
      const obstacle=new THREE.Mesh(geometry,new THREE.MeshBasicMaterial({color:0xffdf7e,transparent:true,opacity:.35,side:THREE.DoubleSide}));
      obstacle.position.copy(target);groups.proposal=new THREE.Group();groups.proposal.add(obstacle);root.add(groups.proposal);
    } else if(data.fix?.kind==='move' && data.fix.position) {
      groups.proposal=new THREE.Group();
      for(const name of ['tree','canopy']) if(groups[name]) {const copy=groups[name].clone();copy.position.fromArray(data.fix.position);groups.proposal.add(copy);}
      root.add(groups.proposal);
    }
    $('show-canopy').checked=true; $('show-terrain').checked=true; $('show-objects').checked=true; $('show-navmesh').checked=true; $('show-fix').checked=false;
    $('fix-preview-label').textContent=data.fix?.kind==='disable'?'Preview fix (ghost tree)':data.fix?.kind==='navcut'?'Preview fix (walking obstacle)':'Preview fix';
    $('scene-fix-note').textContent=data.fix?.kind==='navcut'?'Yellow preview is a schematic obstacle, not the built patch box.':data.fix?.kind==='disable'?'Preview ghosts the tree that approval would remove.':'';
    if (gapLabel) $('scene-fix-note').textContent += ' ' + gapLabel;
    reset();proposal();resize();
  }
  for(const name of ['canopy','terrain','objects','navmesh']) $('show-'+name).onchange=()=>{if(groups[name])groups[name].visible=$('show-'+name).checked;draw();};
  $('show-fix').onchange=proposal;$('scene-reset').onclick=reset;
  $('scene-focus').onclick=()=>{
    const point=currentData?.contact?.[0] || currentData?.markers?.find(marker=>marker.kind==='root'||marker.kind==='footprint')?.position;
    if(point)target.fromArray(point);distance=650;placeCamera();
  };
  function zoomBy(factor) {camera.position.sub(target).multiplyScalar(factor).add(target);controls.update();draw();}
  $('scene-zoom-in').onclick=()=>zoomBy(.8);$('scene-zoom-out').onclick=()=>zoomBy(1.25);
  renderer.domElement.addEventListener('keydown',event=>{if(event.key.startsWith('Arrow'))event.stopPropagation();});
  const controller={show,refreshAction:proposal,id:null};return controller;
}
