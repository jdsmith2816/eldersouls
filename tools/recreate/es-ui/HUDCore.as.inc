   function IsESUIElement(clip)
   {
      return clip == this.Health || clip == this.Magica || clip == this.Stamina || clip == this.CompassShoutMeterHolder || clip == this.ESUISQMHolder;
   }
   function InitESUI()
   {
      if(this.ESUI != undefined)
      {
         return;
      }
      var signet = this.attachMovie("ESUI_Signet","ESUI_Signet",this.getNextHighestDepth());
      var gold = this.attachMovie("ESUI_Gold","ESUI_Gold",this.getNextHighestDepth());
      gold.countText.text = "";
      var breath = this.createEmptyMovieClip("ESUIBreath",this.getNextHighestDepth());
      var breathMeter = breath.createEmptyMovieClip("BreathMeter_mc",2);
      var breathFill = breathMeter.attachMovie("ESUI_BreathFill","ESUIFill",1);
      var breathLayout = ESUI_BREATH;
      this.Health.gotoAndStop("Pause");
      this.Magica.gotoAndStop("Pause");
      this.Stamina.gotoAndStop("Pause");
      this.ESUI = {alpha:0,from:0,target:100,start:getTimer(),maxima:[100,100,100],rows:[
         {clip:signet,x:66,y:39,width:79.2,height:79.2},
         {clip:this.Health,meter:this.Health.HealthMeter_mc,x:137.2,y:59.75,width:664,height:14.8,stat:0},
         {clip:this.Magica,meter:this.Magica.MagickaMeter_mc,flash:this.Magica.MagickaFlashInstance,x:137.2,y:72.3,width:664,height:14.25,stat:1},
         {clip:this.Stamina,meter:this.Stamina.StaminaMeter_mc,flash:this.Stamina.StaminaFlashInstance,x:137.2,y:83.3,width:664,height:15.15,stat:2},
         {clip:this.CompassShoutMeterHolder,reference:this.CompassShoutMeterHolder.Compass.CompassFrame,x:141.265,y:31.97,width:254.555,height:25.2},
         {clip:breath,meter:breathMeter,x:breathLayout.x,y:breathLayout.y,width:breathLayout.width,height:breathLayout.height,stat:3}
      ]};
      var rows = this.ESUI.rows;
      this.ESUI.bars = [rows[1],rows[2],rows[3],rows[5]];
      this.ESUI.gold = gold;
      this.ESUI.sqm = {alpha:0,from:0,target:100,start:this.ESUI.start,beast:false};
      this.ESUI.staminaFade = {alpha:0,from:0,target:100,start:this.ESUI.start};
      this.ESUI.stamina = {mounted:false,from:0,start:-400,width:0};
      this.ESUI.breathFade = {alpha:0,from:0,target:0,start:this.ESUI.start,shown:false};
      // Until the player alias reports that loading ended, the startup clock stays stopped, so the launch,
      // the main menu and the first load cannot finish a phase the alias would then start again.
      this.BeginESUIStartup(true);
      this.InitESUINative();
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         row.fade = this.ESUI;
         if(row.stat != undefined)
         {
            row.frame = row.clip.attachMovie("ESUI_BarFrame","ESUIFrame",row.meter.getDepth() - 1);
            row.reference = row.frame;
            row.fill = row.stat == 0 ? row.meter.HealthLeft.ESUIFill : row.meter.ESUIFill;
            if(row.flash != undefined)
            {
               row.flashBounds = row.flash.getBounds(row.flash);
            }
         }
         if(row.reference == undefined)
         {
            row.reference = row.clip;
         }
         row.bounds = row.reference.getBounds(row.clip);
         row.baseWidth = row.bounds.xMax - row.bounds.xMin;
         row.baseHeight = row.bounds.yMax - row.bounds.yMin;
         if(row.height == undefined)
         {
            row.height = row.width * row.baseHeight / row.baseWidth;
         }
         i = i + 1;
      }
      rows[3].fade = this.ESUI.staminaFade;
      rows[5].fade = this.ESUI.breathFade;
      var fillBounds = breathFill.getBounds(breathMeter);
      var mask = breathMeter.createEmptyMovieClip("ESUIMask",2);
      mask.beginFill(0,100);
      mask.moveTo(0,fillBounds.yMin);
      mask.lineTo(fillBounds.xMax - fillBounds.xMin,fillBounds.yMin);
      mask.lineTo(fillBounds.xMax - fillBounds.xMin,fillBounds.yMax);
      mask.lineTo(0,fillBounds.yMax);
      mask.lineTo(0,fillBounds.yMin);
      mask.endFill();
      mask._x = fillBounds.xMin;
      breathFill.setMask(mask);
      this.ESUI.breathFade.mask = mask;
      this.ESUIReady = true;
      var controller = this.createEmptyMovieClip("ESUIController",this.getNextHighestDepth());
      controller.owner = this;
      controller.onEnterFrame = function()
      {
         this.owner.ApplyESUIPreset();
         this.owner.UpdateESUI();
      };
      this.SetESUIVisibility(this.CheckAgainstHudMode(this.Health),this.CheckAgainstHudMode(this.Stamina));
      this.UpdateESUI();
   }
   function SetESUIMaxima(health, magicka, stamina)
   {
      this.InitESUI();
      this.ESUI.maxima = [health,magicka,stamina];
      this.LayoutESUI();
   }
   function SetESUIGold(count)
   {
      this.ESUI.gold.countText.text = String(count);
   }
   function GetESUIGoldMetrics()
   {
      var gold = this.ESUI.gold;
      var point = {x:gold._x,y:gold._y + gold._height};
      gold._parent.localToGlobal(point);
      var bounds = gold.getBounds(_root);
      var minimum = {x:bounds.xMin,y:bounds.yMin};
      var maximum = {x:bounds.xMax,y:bounds.yMax};
      _root.localToGlobal(minimum);
      _root.localToGlobal(maximum);
      return {x:point.x,y:point.y,xMin:minimum.x,yMin:minimum.y,xMax:maximum.x,yMax:maximum.y,count:gold.countText.text,scaleX:gold._xscale,scaleY:gold._yscale,visible:gold._visible,alpha:gold._alpha};
   }
   function SetESUIBeastForm(beast)
   {
      if(this.ESUI.sqm.beast != beast)
      {
         this.ESUI.sqm.beast = beast;
         this.SetESUISQMTarget();
      }
   }
   function SetESUISQMTarget(start)
   {
      var sqm = this.ESUI.sqm;
      sqm.from = sqm.alpha;
      sqm.target = sqm.beast ? 0 : this.ESUI.target;
      sqm.start = start == undefined ? getTimer() : start;
   }
   function GetESUISQMMetrics()
   {
      var sqm = this.ESUI.sqm;
      var holder = this.ESUISQMHolder;
      return {alpha:holder._alpha,visible:holder._visible,opacity:holder.widget._alpha,widgetVisible:holder.widget._visible,beast:sqm.beast,target:sqm.target,available:holder.widget != undefined};
   }
   function SetESUIVisibility(visible, staminaVisible)
   {
      if(this.ESUI == undefined)
      {
         return;
      }
      var target = visible ? 100 : 0;
      var staminaTarget = staminaVisible ? target : 0;
      var stamina = this.ESUI.staminaFade;
      if(this.ESUI.target != target || stamina.target != staminaTarget)
      {
         this.ESUI.from = this.ESUI.alpha;
         this.ESUI.target = target;
         stamina.from = stamina.alpha;
         stamina.target = staminaTarget;
         this.ESUI.start = stamina.start = getTimer();
         this.SetESUISQMTarget(this.ESUI.start);
         this.SetESUIBreathTarget(this.ESUI.start);
      }
   }
   function SetESUIBreathTarget(start)
   {
      var breath = this.ESUI.breathFade;
      var target = breath.shown ? this.ESUI.target : 0;
      if(breath.target != target)
      {
         breath.from = breath.alpha;
         breath.target = target;
         breath.start = start;
      }
   }
   function StepESUIFade(fade, now)
   {
      fade.alpha = fade.from + (fade.target - fade.from) * Math.min(1,(now - fade.start) / 400);
   }
   function ESUIBarWidth(maximum)
   {
      return 24 + 640 * Math.min(1,Math.max(0,maximum / 950));
   }
   function UpdateESUIMount(feed, now)
   {
      if(feed.MountStamina == undefined)
      {
         return;
      }
      if(!this.Stamina.HorseMode)
      {
         this.Stamina.HorseMode = true;
         this.SetESUIVisibility(this.CheckAgainstHudMode(this.Health),this.CheckAgainstHudMode(this.Stamina));
      }
      var mount = feed.MountStamina();
      var stamina = this.ESUI.stamina;
      var mounted = mount != undefined;
      if(mounted != stamina.mounted)
      {
         stamina.mounted = mounted;
         stamina.from = stamina.width;
         stamina.start = now;
      }
      stamina.maximum = mounted ? mount.maximum : this.ESUI.maxima[2];
   }
   function UpdateESUIBreath(feed, now)
   {
      var breath = feed.Breath == undefined ? undefined : feed.Breath();
      var fade = this.ESUI.breathFade;
      if(breath != undefined && breath.maximum > 0)
      {
         fade.mask._xscale = 100 * Math.min(1,Math.max(0,breath.current / breath.maximum));
      }
      var shown = breath != undefined && breath.current < breath.maximum;
      if(shown != fade.shown)
      {
         fade.shown = shown;
         this.SetESUIBreathTarget(now);
      }
   }
   function LayoutESUI()
   {
      var rect = Stage.visibleRect;
      var width = Math.min(rect.width,rect.height * 16 / 9);
      var height = Math.min(rect.height,rect.width * 9 / 16);
      var scale = width / 1280;
      this.ESUI.content = {x:rect.x + (rect.width - width) / 2,y:rect.y + (rect.height - height) / 2,width:width,height:height,scale:scale};
      this.LayoutESUINative();
      var gold = this.ESUI.gold;
      var goldPoint = {x:this.ESUI.content.x + 1070 * scale,y:this.ESUI.content.y + 640 * scale};
      gold._parent.globalToLocal(goldPoint);
      gold._xscale = 125 * scale;
      gold._yscale = 125 * scale;
      gold._x = goldPoint.x;
      gold._y = goldPoint.y - gold._height;
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         var drawWidth = row.width;
         if(row.stat == 2)
         {
            var stamina = this.ESUI.stamina;
            var staminaWidth = this.ESUIBarWidth(stamina.maximum == undefined ? this.ESUI.maxima[2] : stamina.maximum);
            drawWidth = stamina.width = stamina.from + (staminaWidth - stamina.from) * Math.min(1,(getTimer() - stamina.start) / 400);
         }
         else if(row.stat != undefined && row.stat < 2)
         {
            drawWidth = this.ESUIBarWidth(this.ESUI.maxima[row.stat]);
         }
         var origin = {x:this.ESUI.content.x + row.x * scale,y:this.ESUI.content.y + row.y * scale};
         var extent = {x:origin.x + drawWidth * scale,y:origin.y + row.height * scale};
         row.clip._parent.globalToLocal(origin);
         row.clip._parent.globalToLocal(extent);
         if(row.stat != undefined)
         {
            row.clip._xscale = 100 * (extent.x - origin.x) / drawWidth;
            row.clip._yscale = 100 * (extent.y - origin.y) / row.height;
            row.clip._x = origin.x;
            row.clip._y = origin.y;
            row.frame._yscale = 100 * row.height / 28;
            row.frame.Center._xscale = 100 * (drawWidth - 24) / 401;
            row.frame.Right._x = drawWidth - 12;
            this.LayoutESUIBarLayer(row.meter,row.fill.getBounds(row.meter),12,row.height * 7 / 28,drawWidth - 24,row.height * 17 / 28);
            if(row.flash != undefined)
            {
               this.LayoutESUIBarLayer(row.flash,row.flashBounds,12,row.height * 7 / 28,drawWidth - 24,row.height * 17 / 28);
            }
         }
         else
         {
            row.clip._xscale = 100 * (extent.x - origin.x) / row.baseWidth;
            row.clip._yscale = 100 * (extent.y - origin.y) / row.baseHeight;
            var bounds = row.reference.getBounds(row.clip._parent);
            row.clip._x += origin.x - bounds.xMin;
            row.clip._y += origin.y - bounds.yMin;
         }
         row.drawWidth = drawWidth;
         i = i + 1;
      }
   }
   function LayoutESUIBarLayer(clip, bounds, x, y, width, height)
   {
      clip._xscale = 100 * width / (bounds.xMax - bounds.xMin);
      clip._yscale = 100 * height / (bounds.yMax - bounds.yMin);
      clip._x = x - bounds.xMin * clip._xscale / 100;
      clip._y = y - bounds.yMin * clip._yscale / 100;
   }
   function GetESUIBarMetrics(index, pieceIndex)
   {
      var row = this.ESUI.bars[index];
      var fill = row.fill;
      var names = ["Left","Center","Right","Fill"];
      var clips = [row.frame.Left,row.frame.Center,row.frame.Right,fill];
      var result = {name:["Health","Magicka","Stamina","Breath"][index],pieces:[]};
      var i = 0;
      while(i < clips.length)
      {
         var bounds = clips[i].getBounds(clips[i]._parent);
         var minimum = {x:bounds.xMin,y:bounds.yMin};
         var maximum = {x:bounds.xMax,y:bounds.yMax};
         clips[i]._parent.localToGlobal(minimum);
         clips[i]._parent.localToGlobal(maximum);
         result.pieces.push({name:names[i],xMin:Math.min(minimum.x,maximum.x),yMin:Math.min(minimum.y,maximum.y),xMax:Math.max(minimum.x,maximum.x),yMax:Math.max(minimum.y,maximum.y)});
         i = i + 1;
      }
      if(pieceIndex != undefined)
      {
         return result.pieces[pieceIndex];
      }
      return result;
   }
   function UpdateESUI()
   {
      if(this.ESUI == undefined)
      {
         return;
      }
      this.Health.gotoAndStop("Pause");
      this.Magica.gotoAndStop("Pause");
      this.Stamina.gotoAndStop("Pause");
      var now = getTimer();
      this.UpdateESUIStartup();
      var feed = skse.plugins.ElderSoulsUI;
      this.UpdateESUIMount(feed,now);
      this.UpdateESUIBreath(feed,now);
      this.StepESUIFade(this.ESUI,now);
      this.StepESUIFade(this.ESUI.staminaFade,now);
      this.StepESUIFade(this.ESUI.breathFade,now);
      this.StepESUIFade(this.ESUI.sqm,now);
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         row.clip._visible = row.fade.alpha > 0 || row.fade.target > 0;
         row.clip._alpha = row.fade.alpha;
         i = i + 1;
      }
      this.ESUI.gold._alpha = this.ESUI.alpha;
      this.ESUI.gold._visible = this.ESUI.alpha > 0 || this.ESUI.target > 0;
      var sqm = this.ESUI.sqm;
      this.ESUISQMHolder._alpha = sqm.alpha;
      this.ESUISQMHolder._visible = sqm.alpha > 0 || sqm.target > 0;
      this.LayoutESUI();
   }
   function GetESUIMetrics(index)
   {
      var rect = Stage.visibleRect;
      var breath = this.ESUI.breathFade;
      var result = {visibleRect:{x:rect.x,y:rect.y,width:rect.width,height:rect.height},content:this.ESUI.content,maxima:this.ESUI.maxima,alpha:this.ESUI.alpha,
         mounted:this.ESUI.stamina.mounted,staminaMaximum:this.ESUI.stamina.maximum,breathShown:breath.shown,breathFraction:breath.mask._xscale / 100,rows:[]};
      var names = ["Signet","Health","Magicka","Stamina","Compass","Breath"];
      var i = 0;
      while(i < this.ESUI.rows.length)
      {
         var row = this.ESUI.rows[i];
         var bounds = row.reference.getBounds(row.clip._parent);
         var minimum = {x:bounds.xMin,y:bounds.yMin};
         var maximum = {x:bounds.xMax,y:bounds.yMax};
         row.clip._parent.localToGlobal(minimum);
         row.clip._parent.localToGlobal(maximum);
         result.rows.push({name:names[i],canonicalX:row.x,canonicalY:row.y,canonicalWidth:row.drawWidth,xMin:minimum.x,yMin:minimum.y,xMax:maximum.x,yMax:maximum.y,alpha:row.clip._alpha,visible:row.clip._visible});
         i = i + 1;
      }
      if(index != undefined)
      {
         return result.rows[index];
      }
      return result;
   }
   function ResolveESUIClip(names)
   {
      var clip = this._parent;
      var i = 0;
      while(i < names.length && clip != undefined)
      {
         clip = clip[names[i]];
         i = i + 1;
      }
      return clip;
   }
   function InitESUINative()
   {
      var preset = ESUI_NATIVE_PRESET;
      this.ESUI.nativeRows = preset.rows;
      this.ESUI.nativeWrites = preset.writes;
   }
   function ApplyESUIPreset()
   {
      var writes = this.ESUI.nativeWrites;
      if(writes == undefined)
      {
         return;
      }
      var fields = ["_x","_y","_xscale","_yscale","_alpha","_rotation","_visible"];
      var i = 0;
      while(i < writes.length)
      {
         var write = writes[i];
         var clip = this.ResolveESUIClip(write.tokens);
         if(clip != undefined)
         {
            var j = 0;
            while(j < fields.length)
            {
               var field = fields[j];
               if(write.properties[field] != undefined)
               {
                  clip[field] = write.properties[field];
               }
               j = j + 1;
            }
         }
         i = i + 1;
      }
      delete this.ESUI.nativeWrites;
   }
   function LayoutESUINative()
   {
      // Skyrim Souls RE writes the stealth meter back into a variable of the same name when a menu opens or closes.
      // GFx reads that variable before the timeline child, and it is not a usable clip, so the meter's path stops resolving.
      delete this.StealthMeterInstance;
      var content = this.ESUI.content;
      var i = 0;
      while(i < this.ESUI.nativeRows.length)
      {
         var row = this.ESUI.nativeRows[i];
         var clip = this.ResolveESUIClip(row.tokens);
         if(clip != undefined && !this.IsESUIElement(clip) && row.owner == undefined)
         {
            if(row.configuredClip != clip)
            {
               if(row.alpha != undefined)
               {
                  clip._alpha = row.alpha;
               }
               clip._rotation = row.rotation;
               row.configuredClip = clip;
            }
            var point = {x:content.x + row.x * content.scale,y:content.y + row.y * content.scale};
            clip._parent.globalToLocal(point);
            clip._xscale = row.scaleX * content.scale;
            clip._yscale = row.scaleY * content.scale;
            clip._x = point.x;
            clip._y = point.y;
         }
         i = i + 1;
      }
   }
   function GetESUINativeMetrics(index)
   {
      var row = this.ESUI.nativeRows[index];
      var clip = this.ResolveESUIClip(row.tokens);
      var point = {x:clip._x,y:clip._y};
      clip._parent.localToGlobal(point);
      return {path:row.path,owner:row.owner,canonicalX:row.x,canonicalY:row.y,scaleX:clip._xscale,scaleY:clip._yscale,alpha:clip._alpha,visible:clip._visible,x:point.x,y:point.y,available:clip != undefined};
   }
